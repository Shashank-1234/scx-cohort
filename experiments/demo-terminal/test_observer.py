#!/usr/bin/env python3
"""Exact-prefix checks against real validated traces; screen compression is separate."""
import json,unittest,shutil,tempfile
from pathlib import Path
from observer import Playback
B=Path(__file__).resolve().parent;ROOT=B.parents[1]
SAVED=B/'results/20261210T185552Z_terminal/guest/traces/pair'
class Observer(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.models=[Playback.load(SAVED/a,ROOT/'src/env/guest/trace_check.py') for a in ['eevdf','ctick']]
 def test_exact_prefix_at_every_event_and_midpoint(self):
  for m in self.models:
   for a,b in zip(m.events,m.events[1:]):
    for at in [a,(a+b)//2,b]:
     expected=sum(max(0,min(at,z['end_ns'])-z['start_ns']) for z in m.result['occupancy_intervals'] if z['workers_running']==4 and z['start_ns']<at)
     self.assertEqual(m.metrics(at)['all_four_overlap_ns'],expected)
     self.assertEqual(m.metrics(at)['distinct_workers'],len(set(m.state(at).values())&m.workers))
 def test_endpoints_and_event_step(self):
  for m in self.models:
   self.assertEqual(m.metrics(m.begin)['all_four_overlap_ns'],0)
   self.assertEqual(m.metrics(m.end)['all_four_overlap_ns'],m.result['all_four_overlap_ns'])
   for a,b in zip(m.events,m.events[1:]):self.assertEqual(m.next_event(a),b)
 def test_cells_width_window_speed_do_not_change_measurement(self):
  for m in self.models:
   at=(m.begin+m.end)//2;before=m.metrics(at)
   for speed in [.01,.05,2]:
    for width in [20,84]:
     frame=m.frame(at,width,13_000_000,speed=speed)
     self.assertIn('not instantaneous live',frame)
     self.assertNotIn('Ctick',frame);self.assertNotIn('ctick',frame)
     if m.meta['arm']=='ctick':self.assertIn('scx_cohort',frame)
     self.assertEqual(m.metrics(at),before)
 def test_loss_is_rejected_before_playback(self):
  with tempfile.TemporaryDirectory(prefix='observer-loss-') as d:
   target=Path(d)/'ctick';shutil.copytree(SAVED/'ctick',target)
   trace=target/'trace.txt';trace.write_text('LOST 1 EVENTS\n'+trace.read_text())
   with self.assertRaises(ValueError):Playback.load(target,ROOT/'src/env/guest/trace_check.py')
 def test_simultaneous_migration_and_idle_are_distinct(self):
  # Same worker migrates atomically at t=5; all4 overlap [0,5), then3.
  iv={str(c):[{'start_ns':0,'end_ns':10,'tid':c}] for c in range(1,5)}
  iv['1']=[{'start_ns':0,'end_ns':5,'tid':1},{'start_ns':5,'end_ns':10,'tid':0}]
  iv['2']=[{'start_ns':0,'end_ns':5,'tid':2},{'start_ns':5,'end_ns':10,'tid':1}]
  r={'status':'PASS','clock':{'verified':True},'invariants':{'fixture':True},'bounds':{'analysis_begin_ns':0,'analysis_end_ns':10},'duration_ns':10,'on_cpu_intervals':iv,'occupancy_intervals':[{'start_ns':0,'end_ns':5,'workers_running':4},{'start_ns':5,'end_ns':10,'workers_running':3}],'all_four_overlap_ns':5,'all_four_overlap_fraction':.5}
  m=Playback(r,{'worker_tids':[1,2,3,4],'competitor_tids':[5,6,7,8],'arm':'fixture'})
  self.assertEqual(m.metrics(5)['distinct_workers'],3);self.assertEqual(m.metrics(7)['all_four_overlap_ns'],5)
  self.assertEqual(m.role(0),'.');self.assertEqual(m.role(999),'o');self.assertEqual(m.next_event(0),5)
if __name__=='__main__':unittest.main()
