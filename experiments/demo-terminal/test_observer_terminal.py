#!/usr/bin/env python3
"""Real PTY input, animation, bounded pause, and terminal restoration checks."""
import fcntl,json,os,pty,select,signal,struct,subprocess,sys,termios,time
from pathlib import Path
B=Path(__file__).resolve().parent;ROOT=B.parents[1];O=B/'observer-tests';O.mkdir(exist_ok=True)
CAP=B/'results/20261210T185552Z_terminal/guest/traces/pair/ctick'

def run(mode):
 master,slave=pty.openpty();fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack('HHHH',32,120,0,0));before=termios.tcgetattr(slave)
 cmd=[sys.executable,str(B/'view_trace.py'),'--animate','--color','--checker',str(ROOT/'src/env/guest/trace_check.py'),'--wall-limit','2','--speed','10']
 if mode!='complete':cmd+=['--paused']
 if mode=='limit':cmd[cmd.index('--wall-limit')+1]='.4'
 p=subprocess.Popen(cmd+[str(CAP)],stdin=slave,stdout=slave,stderr=slave,start_new_session=True)
 data=bytearray();start=time.monotonic();actions=[]
 def read_until(token,deadline=2):
  until=time.monotonic()+deadline
  while token not in data:
   if time.monotonic()>until:raise AssertionError((mode,token,bytes(data)[-1000:]))
   if select.select([master],[],[],.05)[0]:
    try:data.extend(os.read(master,65536))
    except OSError:break
 if mode in ['controls','interrupt']:
  read_until(b'PAUSED')
  if mode=='controls':
   os.write(master,b'n');actions.append('n')
   from observer import Playback
   m=Playback.load(CAP,ROOT/'src/env/guest/trace_check.py');stamp=(m.next_event(m.begin)-m.begin)/1e6
   read_until(f'Original trace elapsed: {stamp:10.3f} ms'.encode())
   time.sleep(.1);os.write(master,b' ');actions.append('resume');read_until(b'PLAYING')
   os.write(master,b' ');actions.append('pause');time.sleep(.1);os.write(master,b'q');actions.append('skip')
  else:os.kill(p.pid,signal.SIGINT);actions.append('SIGINT')
 while p.poll() is None or select.select([master],[],[],.01)[0]:
  if time.monotonic()-start>4:p.kill();raise AssertionError('PTY test exceeded bound')
  if select.select([master],[],[],.02)[0]:
   try:data.extend(os.read(master,65536))
   except OSError:break
 p.wait();after=termios.tcgetattr(slave);os.close(master);os.close(slave)
 (O/(mode+'.ansi')).write_bytes(data)
 # macOS may set transient PENDIN when returning to canonical input.
 bnorm=before.copy();anorm=after.copy();bnorm[3]&=~getattr(termios,'PENDIN',0);anorm[3]&=~getattr(termios,'PENDIN',0)
 assert bnorm==anorm,(mode,'terminal attributes not restored',before,after)
 assert b'\x1b[?25h\x1b[?1049l' in data,(mode,'cursor/screen not restored')
 if mode=='complete':assert b': complete,' in data
 if mode=='controls':assert b': skipped,' in data and b'PAUSED' in data and b'PLAYING' in data
 if mode=='limit':assert b': wall_limit, 0.000ms' in data
 if mode!='interrupt':assert p.returncode==0
 (O/(mode+'.ansi')).write_bytes(data)
 return {'mode':mode,'rc':p.returncode,'wall_s':time.monotonic()-start,'termios_restored':bnorm==anorm,'transient_PENDIN_ignored':bool((before[3]^after[3])&getattr(termios,'PENDIN',0)),'screen_cursor_restored':True,'actions':actions}
if __name__=='__main__':
 results=[run(m) for m in ['controls','interrupt','limit','complete']]
 (O/'terminal-tests.json').write_text(json.dumps({'status':'PASS','results':results},indent=2)+'\n');print(json.dumps(results,indent=2))
