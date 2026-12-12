"""Final evaluation helpers; legacy matrices do not call these."""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import time

CORRECTED='2845c8acbb03844c51d152d64fbb87d0d559b8073e1bc52f294c440f164d395d'
PRE_FIX='925766957df2201962c38987acacfc46cc45a67f0371e0bb2cf447af8669d480'
BLOCKS={'aligned-spin':['A0','C0','E','Coff','Cpre','Ctick'],
        'aligned-block':['A0','E','Ctick'], 'aligned-boundary':['Cboundary'],
        'skew-spin':['A0','C0','Ctick','Cboundary']}

def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def frequency():
    data={}
    text=Path('/proc/cpuinfo').read_text()
    for cpu in range(1,5):
        values={}
        for field in ('scaling_governor','scaling_cur_freq'):
            p=Path(f'/sys/devices/system/cpu/cpu{cpu}/cpufreq',field)
            values[field]=p.read_text().strip() if p.exists() else 'unavailable'
        values['cpu_mhz']='unavailable'
        for section in text.split('\n\n'):
            pairs=dict(line.split(':',1) for line in section.splitlines() if ':' in line)
            pairs={k.strip():v.strip() for k,v in pairs.items()}
            if pairs.get('processor')==str(cpu): values['cpu_mhz']=pairs.get('cpu MHz','unavailable')
        data[str(cpu)]=values
    return data

def speed(a, n=5_000_000, reps=3):
    def one(cpu):
        run=subprocess.run([os.path.join(a.bin,'barrier'),'--calibrate','--cpus',str(cpu),
                            '--cal-iters',str(n),'--cal-reps',str(reps)],capture_output=True,text=True,check=True,timeout=30)
        return str(cpu),json.loads(run.stdout)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        return dict(pool.map(one,range(1,5)))

def snapshot(procs,shms,base_snapshot):
    result=base_snapshot(procs,shms)
    for role,s in shms.items():
        tids=struct.unpack_from('<16i',s.m,144)[:s.nthreads()]
        result[role+'_tids']=list(tids)
    result['snapshot_end_ns']=time.monotonic_ns()
    result['snapshot_width_ns']=result['snapshot_end_ns']-result['t_ns']
    return result

def machine(a):
    return {'kernel':os.uname().release,'cmdline':Path('/proc/cmdline').read_text().strip(),
            'cpus':'1-4','threads':4,'source_id':Path('/opt/gangsched/src/SRC_ID').read_text().strip(),
            'corrected_binary':a.corrected_binary,'corrected_sha256':sha(a.corrected_binary),
            'pre_fix_binary':a.pre_fix_binary,'pre_fix_sha256':sha(a.pre_fix_binary) if Path(a.pre_fix_binary).exists() else None,
            'frequency':frequency()}

def verify(a):
    if os.uname().release!='6.17.0-41-generic': raise ValueError('wrong kernel')
    if a.cpus!='1-4' or a.threads!=4: raise ValueError('final placement mismatch')
    if sha(a.corrected_binary)!=CORRECTED or sha(a.pre_fix_binary)!=PRE_FIX: raise ValueError('binary hash mismatch')
    skew='skew_tick=1' in Path('/proc/cmdline').read_text().split()
    if skew!=(a.final_block=='skew-spin'): raise ValueError('declared boot condition mismatch')
