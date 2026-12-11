#!/usr/bin/env python3
"""Read-only validation of a completed terminal demo and preserved final inputs."""
import hashlib,importlib.util,json,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];B=Path(__file__).resolve().parent
rid=(B/'latest-run.txt').read_text().strip();O=B/'results'/rid;G=O/'guest'
timing=json.loads((O/'timing.json').read_text());assert timing['success'] and timing['duration_s']<300 and timing['initial_vm']==timing['final_vm']
manifest=json.loads((ROOT/'experiments/final/manifest.json').read_text())
for p,h in manifest['source_sha256'].items():assert hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==h
count=0
for line in (ROOT/'experiments/final/analysis/20261210T063744Z_final/raw-SHA256SUMS').read_text().splitlines():
 digest,path=line.split(None,1);assert hashlib.sha256((ROOT/path.strip()).read_bytes()).hexdigest()==digest;count+=1
for p,h in json.loads((ROOT/'experiments/final/freeze-sha256.json').read_text()).items():assert hashlib.sha256((ROOT/'experiments/final'/p).read_bytes()).hexdigest()==h
report=ROOT/'docs/report/final/report.pdf';visual=json.loads((report.parent/'visual-review.json').read_text());assert hashlib.sha256(report.read_bytes()).hexdigest()==visual['pdf_sha256']
checker=ROOT/'src/env/guest/trace_check.py';spec=importlib.util.spec_from_file_location('validated',checker);c=importlib.util.module_from_spec(spec);spec.loader.exec_module(c)
metrics={}
for arm in ['eevdf','ctick']:
 path=G/'traces/pair'/arm;m=c.analyse(path);assert m['status']=='PASS' and not m['phase']['usable']
 _,markers,_=c.load_events(path/'trace.txt')
 for name in ['T2_ANALYSIS_BEGIN','T2_ANALYSIS_END','T2_RECORD_END']:assert markers[name][0]['cpu']==0
 controls=json.loads((path/'control-affinity.json').read_text());assert all(v['affinity']==[0] for v in controls.values())
 meta=json.loads((path/'metadata.json').read_text());assert meta['workload']['iters']==10140 and all(x['cpus_allowed_list']=='1-4' for x in meta['workers']+meta['competitors'])
 metrics[arm]={'all_four_overlap_fraction':m['all_four_overlap_fraction'],'duration_ns':m['duration_ns'],'clock':m['clock']['verified'],'invariants':m['invariants']}
for arm in ['E','Ctick']:
 a=json.loads((G/'throughput'/(arm+'-affinity.json')).read_text())[0];assert a['controller_affinity']==[0]
 assert all(x['affinity']==[0] for x in a['benchmark_mains'].values())
 assert all(x['affinity']==[0] for x in a['loader_threads'])
 assert all(x['affinity']==[1,2,3,4] for v in a['workers'].values() for x in v)
for line in (G/'throughput/live.jsonl').read_text().splitlines():assert json.loads(line)['monitor_affinity']==[0]
summary=json.loads((G/'throughput/summary.json').read_text());assert all(r['state_after']['state']=='disabled' for r in summary)
assert json.loads((G/'process-check.json').read_text())['remaining']==[]
observer={'requested':bool(timing.get('playback'))}
if timing.get('playback'):
 sys.path.insert(0,str(B));from observer import Playback
 assert timing['playback_after_VM_restoration'] and timing['playback_outcome']=='completed'
 for row in timing['playback']:
  model=Playback.load(G/'traces/pair'/row['arm'],checker)
  assert row['status']=='complete' and row['all_four_overlap_ns']==model.result['all_four_overlap_ns']
  assert row['trace_elapsed_ns']==model.result['duration_ns']
 observer.update(status='PASS',host_after_cleanup=True,exact_capture_totals=True,wall_s=timing['playback_duration_s'])

subprocess.run([sys.executable,str(B/'test_view.py')],check=True)
result={'status':'PASS','run_id':rid,'duration_s':timing['duration_s'],'raw_files_unchanged':count,'frozen_sources_unchanged':len(manifest['source_sha256']),'frozen_spec_unchanged':True,'report_unchanged':True,'cpu0_affinity_audit':'PASS','clock_probe_guard_exception':'brief pre-analysis visits to CPUs1-4 required; analysis markers and all controls CPU0','traces':metrics,'observer':observer,'throughput':summary,'vm_restored_to':timing['final_vm'],'interrupt_test':json.loads((B/'interrupt-test.json').read_text()),'source_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in B.glob('*.py')}}
(B/'validation.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
