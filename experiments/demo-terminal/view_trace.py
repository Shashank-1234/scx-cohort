#!/usr/bin/env python3
"""Stdlib terminal view of unchanged validated trace_check.analyse output."""
import argparse,importlib.util,json,sys
from pathlib import Path

def display_arm(arm):
 return {'Ctick':'scx_cohort','ctick':'scx_cohort','E':'EEVDF','eevdf':'EEVDF'}.get(arm,arm)

def cell(intervals,lo,hi,workers,competitors):
 totals={'W':0,'C':0,'.':0}
 for z in intervals:
  overlap=max(0,min(hi,z['end_ns'])-max(lo,z['start_ns']))
  if overlap:totals['W' if z['tid'] in workers else 'C' if z['tid'] in competitors else '.']+=overlap
 for key,n in totals.items():
  if n>=(hi-lo)*.99:return key
 return ':'

def load_capture(path,checker):
 spec=importlib.util.spec_from_file_location('validated_checker',checker);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
 p=Path(path);result=mod.analyse(p);meta=json.loads((p/'metadata.json').read_text())
 return result,meta

def render(path,checker,color=False):
 p=Path(path);result,meta=load_capture(p,checker)
 print(f"\nACTUAL TRACE: {display_arm(meta['arm'])}  capture group={p.parent.name}")
 print('Clock PASS | zero required loss | known CPU states | occupancy invariants PASS')
 print('First80ms from marked analysis boundary; 1ms cells: W worker, C competitor, : mixed, . other/idle')
 print('How to read: each row is one CPU; each character is 1 ms. W (orange) = gang worker, C (cyan) = competitor.')
 print('A column of W on all four rows = all four workers running at that millisecond.')
 print('      0         10        20        30        40        50        60        70     80ms')
 start=result['bounds']['analysis_begin_ns'];w=set(meta['worker_tids']);c=set(meta['competitor_tids'])
 colors={'W':'\033[38;5;208m','C':'\033[36m',':':'\033[37m','.':'\033[90m'}
 for cpu in ['1','2','3','4']:
  chars=[cell(result['on_cpu_intervals'][cpu],start+i*1_000_000,start+(i+1)*1_000_000,w,c) for i in range(80)]
  print(f'CPU{cpu} |'+''.join(colors[ch]+ch+'\033[0m' if color else ch for ch in chars)+'|')
 print(f"All-four overlap / ENTIRE capture: {result['all_four_overlap_fraction']*100:.3f}%  ({result['all_four_overlap_ns']/1e6:.3f}ms / {result['duration_ns']/1e6:.3f}ms)")
 print('Occupancy ms [0,1,2,3,4 workers]:',', '.join(f"{result['occupancy_ns'][str(i)]/1e6:.3f}" for i in range(5)))
 print(f"Trace-scheduled gang CPU: {result['gang_scheduled_cpu_time_ns']/1e9:.6f}CPU-s (includes IRQ/host pauses; NOT kernel task runtime)")
 print('Window phase/edge timing unavailable. Timeline cells are display compression; exact overlap uses all switch timestamps.')
 print(f">>> {display_arm(meta['arm'])}: all four workers on CPUs simultaneously for {result['all_four_overlap_fraction']*100:.1f}% of the 2 s trace.")
 return result
if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('capture',nargs='+',type=Path);a.add_argument('--checker',type=Path,required=True);a.add_argument('--color',action='store_true');a.add_argument('--animate',action='store_true');a.add_argument('--speed',type=float,default=.05,help='original trace seconds per wall second (default .05 =20x slow)');a.add_argument('--wall-limit',type=float,default=None,help='optional wall seconds per capture (default: unlimited)');a.add_argument('--paused',action='store_true');v=a.parse_args()
 for p in v.capture:
  if v.animate:
   from observer import Playback,play,positive
   play(Playback.load(p,v.checker),v.color,positive(str(v.speed)),positive(str(v.wall_limit)) if v.wall_limit is not None else None,v.paused)
  else:render(p,v.checker,v.color)
