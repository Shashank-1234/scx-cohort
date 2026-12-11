"""Bounded actual interruption while corrected loader is active; no matrix run."""
import json,os,signal,subprocess,time
from pathlib import Path
B=Path(__file__).resolve().parent;root=B.parents[1];log=B/'test-interrupt-session.log'
started=time.monotonic()
with log.open('w') as out:
 p=subprocess.Popen(['python3',str(B/'run.py')],cwd=root,stdout=out,stderr=subprocess.STDOUT)
 try:
  deadline=time.monotonic()+80
  while 'ACTIVE Ctick' not in log.read_text():
   if p.poll() is not None:raise RuntimeError('Demo exited before interruption point')
   if time.monotonic()>deadline:raise TimeoutError('Active Ctick not observed')
   time.sleep(.2)
  p.send_signal(signal.SIGINT);rc=p.wait(timeout=35)
 except BaseException:
  p.kill();p.wait();raise
rid=(B/'latest-run.txt').read_text().strip();O=B/'results'/rid;timing=json.loads((O/'timing.json').read_text())
assert rc!=0 and not timing['success'] and timing['final_vm']==timing['initial_vm']=='Stopped'
cleanup=(O/'interrupt-cleanup.log').read_text();assert 'targeted abort cleanup complete' in cleanup
console=(O/'guest/throughput/001_Ctick_spin_10/sched.out').read_text();assert 'EXIT: unregistered from user space' in console
result={'status':'PASS','run_id':rid,'expected_exit_nonzero':rc,'scheduler_was_active':True,'clean_unregister':True,'original_vm_stopped':True,'duration_s':time.monotonic()-started}
(B/'interrupt-test.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
