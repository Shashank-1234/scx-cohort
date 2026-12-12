#!/usr/bin/env python3
"""CSE506 editorial figures: focused comparisons and current scheduler labels.
All input data are hashed copies of frozen replay or explicitly exploratory
read-only timing derivatives. Scheduler palette is constant; chart grammars vary.
"""
import hashlib,json,statistics as st
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle,FancyArrowPatch,FancyBboxPatch,Patch
from matplotlib.lines import Line2D
from matplotlib.colors import LogNorm
import numpy as np
H=Path(__file__).resolve().parent;D=H/'data';O=H/'figures';O.mkdir(exist_ok=True)
R=json.loads((D/'records.json').read_text());C=json.loads((D/'cells.json').read_text());X=json.loads((D/'exploratory/assembly-summary.json').read_text())
plt.rcParams.update({'font.family':'serif','font.serif':['Times New Roman','Nimbus Roman','STIXGeneral'],'mathtext.fontset':'stix','font.size':9,'axes.titlesize':9.5,'axes.labelsize':8.7,'xtick.labelsize':8.2,'ytick.labelsize':8.2,'legend.fontsize':8,'pdf.fonttype':42,'ps.fonttype':42,'axes.spines.top':False,'axes.spines.right':False,'axes.linewidth':.6,'xtick.major.size':2.5,'ytick.major.size':2.5})
BLUE='#0072B2';ORANGE='#D55E00';PURPLE='#7B3294';GRAY='#555555';GREEN='#009E73';LIGHT='#e4e4e4'
COL={'E':BLUE,'eevdf':BLUE,'Ctick':ORANGE,'ctick':ORANGE,'Cboundary':PURPLE,'boundary':PURPLE,'Cpre':GRAY,'Coff':'#999999','A0':GREEN,'C0':GREEN}
SERVICE={'worker_share','competitor_share','worker_efficiency','worker_cpu_s','competitor_cpu_s'}
M={'version':'editorial v6 labels and four-arm efficiency','run_id':'20261210T063744Z_final','sources':{str(p.relative_to(H)):hashlib.sha256(p.read_bytes()).hexdigest() for base in [D,H/'audit-supplement/results',H/'audit-supplement/scripts'] for p in base.rglob('*') if p.is_file() and '__pycache__' not in p.parts},'encodings':COL,'display_labels':{'A0':'Worker standalone','C0':'Tenant standalone','E':'EEVDF','Coff':'Shared queue, no coordination','Ctick':'scx_cohort','ctick':'scx_cohort'},'editorial_selection':'Pre-fix retained in frozen records, omitted from current figures at owner request; no eligibility rules changed','panels':{}}
def rows(b,arm,kind='synthetic',policy=''):return sorted([x for x in R if (x['block'],x['arm'],x['kind'],x.get('policy',''))==(b,arm,kind,policy)],key=lambda x:x['rep'])
def valid(rr,key):return [x for x in rr if x.get('primary_valid') and x.get(key) is not None and (key not in SERVICE or x.get('service_valid'))]
def vals(rr,key,scale=1):return np.array([x[key]*scale for x in valid(rr,key)])
def register(panel,rr,key,**extra):
 groups={}
 for x in rr:groups.setdefault((x['block'],x['kind'],x.get('policy',''),x['arm']),[]).append(x)
 for group,gr in groups.items():
  vv=vals(gr,key);c=next(c for c in C if (c['block'],c['kind'],c['policy'],c['arm'])==group)
  assert c[key]['n']==len(vv)
  if len(vv):assert np.isclose(c[key]['median'],np.median(vv))
 M['panels'][panel]={'metric':key,'included':[x['raw'] for x in valid(rr,key)],'excluded':[{'raw':x['raw'],'issues':x['issues']} for x in rr if x not in valid(rr,key)],'references':sorted({x[k] for x in rr for k in ['matched_worker_reference','matched_competitor_reference'] if x.get(k)}),'cell_statistics':[{'block':g[0],'kind':g[1],'policy':g[2],'arm':g[3],'n':len(vals(gr,key)),'median':float(np.median(vals(gr,key))) if len(vals(gr,key)) else None} for g,gr in groups.items()],**extra}
def save(fig,name):
 fig.savefig(O/(name+'.pdf'),metadata={'CreationDate':None,'ModDate':None});fig.savefig(O/(name+'.png'),dpi=210);plt.close(fig)
def grid(ax,axis='y'):ax.grid(axis=axis,alpha=.20,lw=.4);ax.set_axisbelow(True)
def box(ax,x,y,w,h,text,color=GRAY,fc='white',size=8.2):
 ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle='round,pad=0.008,rounding_size=0.012',lw=.7,ec=color,fc=fc));ax.text(x+w/2,y+h/2,text,ha='center',va='center',fontsize=size,color=color)
def arrow(ax,a,b,color=GRAY,style='-',lw=.8,**kw):ax.add_patch(FancyArrowPatch(a,b,arrowstyle='->',mutation_scale=7,color=color,lw=lw,linestyle=style,**kw))

# 1. Restore v2 motivation and all mechanisms, separated by a clear hierarchy.
fig=plt.figure(figsize=(3.335,3.20));ax=fig.add_axes([.01,.01,.98,.98]);ax.set(xlim=(0,1.015),ylim=(0,1));ax.axis('off')
ax.text(.015,.99,'(a) Same service, different worker overlap',va='top',fontsize=8.7,fontweight='bold')
for j,(label,pats,col) in enumerate([('Independent',['WWCC','CCWW','WCWC','CWCW'],BLUE),('Coordinated',['WWCC']*4,ORANGE)]):
 x=.17+j*.43;ax.text(x+.14,.925,label,ha='center',fontsize=8)
 for i,pat in enumerate(pats):
  y=.879-i*.035
  if j==0:ax.text(.018,y+.01,f'CPU{i+1}',va='center',fontsize=7.4)
  for k,ch in enumerate(pat):ax.add_patch(Rectangle((x+k*.071,y),.068,.022,fc=col if ch=='W' else LIGHT,ec='none'))
ax.text(.5,.735,'Color: workers; gray: tenants. Schematic, not data.',ha='center',fontsize=7.1)
ax.text(.015,.695,'(b) Shared preference, local decisions',fontsize=8.7,fontweight='bold')
ax.text(.51,.650,'Runnable / waking task',ha='center',fontsize=7.6)
arrow(ax,(.51,.641),(.51,.620))
box(ax,.285,.545,.45,.073,'comm prefix or registered TGID?',size=7.2)
box(ax,.025,.405,.405,.09,'Worker DSQ\nweighted virtual time',ORANGE,size=8)
box(ax,.535,.405,.405,.09,'Tenant (others) DSQ\nweighted virtual time',GRAY,size=8)
arrow(ax,(.40,.545),(.23,.499),ORANGE);arrow(ax,(.62,.545),(.74,.499));ax.text(.18,.530,'match',fontsize=6.9,color=ORANGE);ax.text(.77,.530,'other',fontsize=6.9)
box(ax,.30,.245,.625,.105,'Per-CPU dispatch\npreferred DSQ; other if no eligible task',size=7.8)
arrow(ax,(.23,.405),(.46,.352),ORANGE);arrow(ax,(.74,.405),(.76,.352))
box(ax,.025,.245,.205,.105,'Shared clock\nG ↔ T\n10 ms each',size=7.1);arrow(ax,(.232,.297),(.298,.297))
for i in range(4):
 x=.025+i*.225;box(ax,x,.115,.18,.075,f'CPU{i+1}\nlocal DSQ',size=7.4);arrow(ax,(.61,.244),(x+.09,.192),lw=.55)
# Direct local insertion in select_cpu bypasses the shared DSQs.
arrow(ax,(.80,.65),(.975,.65),GREEN,style='--');arrow(ax,(.975,.65),(.975,.153),GREEN,style='--');arrow(ax,(.975,.153),(.885,.153),GREEN,style='--')
ax.text(1.008,.409,'Idle CPU: direct insertion',rotation=90,ha='center',va='center',fontsize=7.1,color=GREEN)
ax.text(.02,.077,'Local: slice cap + tick',fontsize=7.9)
ax.text(.51,.077,'Optional boundary (-b):',fontsize=7.9)
ax.text(.51,.039,'asynchronous preemption',fontsize=7.4)
ax.text(.02,.010,'Fallback is work-conserving; wake-kick is disabled in final arms.',fontsize=7)
save(fig,'motivation-design');M['panels']['design']={'type':'conceptual, not empirical','restored_from':'revisions/v2/figures/motivation-design.pdf','paths':['independent versus coordinated same-service motivation','comm prefix or registered TGID','gang and tenant weighted-vtime DSQs','shared clock alternating G/T windows','per-CPU dispatch and work-conserving fallback','per-CPU local DSQs','idle-CPU direct insertion','slice caps and tick-mediated enforcement','optional asynchronous boundary preemption','wake-kick disabled']}

# 2. Actual timelines dominate; only two pooled occupancy bars, each sums100%.
fig=plt.figure(figsize=(7,3.10));gs=fig.add_gridspec(2,2,height_ratios=[1.6,1],left=.08,right=.99,bottom=.21,top=.85,hspace=.72,wspace=.26)
for j,arm in enumerate(['eevdf','ctick']):
 ax=fig.add_subplot(gs[0,j]);t=json.loads((D/f'traces/block2-r1-{arm}.json').read_text());meta=json.loads((D/f'traces/{arm}-metadata.json').read_text());start=t['bounds']['analysis_begin_ns']
 for i,cpu in enumerate(['1','2','3','4']):
  for tids,color in [(set(meta['competitor_tids']),LIGHT),(set(meta['worker_tids']),COL[arm])]:
   bars=[((max(start,z['start_ns'])-start)/1e6,(min(start+80_000_000,z['end_ns'])-max(start,z['start_ns']))/1e6) for z in t['on_cpu_intervals'][cpu] if z['tid'] in tids and min(start+80_000_000,z['end_ns'])>max(start,z['start_ns'])]
   ax.broken_barh(bars,(3-i-.31,.62),facecolors=color)
 ax.set(xlim=(0,80),ylim=(-.6,3.6),yticks=range(4),yticklabels=['CPU4','CPU3','CPU2','CPU1'],xticks=[0,20,40,60,80],xlabel='Time from capture start (ms)',title='EEVDF' if j==0 else 'scx_cohort');grid(ax,'x');ax.spines['left'].set_visible(False)
 M['panels']['B-timeline-'+arm]={'raw':f'block2-traces/r1/{arm}','selection':'lowest-numbered capture r1, first80ms from marked analysis start','interval_ns':[start,start+80_000_000]}
ax=fig.add_subplot(gs[1,0]);shades=['#ffffff','#d9d9d9','#b0b0b0','#777777','#303030'];pooled_out=[]
for i,arm in enumerate(['eevdf','ctick']):
 rr=rows(2,arm,'trace');p=np.array([sum(x['occupancy_ns'][str(k)] for x in rr)/sum(x['duration_s']*1e9 for x in rr) for k in range(5)]);assert np.isclose(p.sum(),1);left=0
 for k in range(5):ax.barh(1-i,p[k]*100,left=left,height=.47,color=shades[k],ec=COL[arm],lw=.5);left+=p[k]*100
 pooled_out.append(p.tolist())
ax.set(xlim=(0,100),ylim=(-.6,1.6),yticks=[1,0],yticklabels=['EEVDF','scx_cohort'],xticks=[0,50,100],xlabel='Fraction of pooled capture time (%)',title='Worker occupancy');ax.tick_params(axis='y',length=0)
ax.legend(handles=[Patch(fc=shades[k],ec=GRAY,lw=.4,label=str(k)) for k in range(5)],loc='upper center',bbox_to_anchor=(.5,-.53),ncol=5,frameon=False,handlelength=.8,columnspacing=.6,handletextpad=.25,fontsize=7.5)
M['panels']['B-occupancy']={'raw':[x['raw'] for arm in ['eevdf','ctick'] for x in rows(2,arm,'trace')],'metric':'sum bin nanoseconds / sum capture nanoseconds','aggregation':'pooled duration-weighted, each stack100%','fractions_by_arm':pooled_out}
ax=fig.add_subplot(gs[1,1])
for j,arm in enumerate(['eevdf','ctick']):
 v=vals(rows(2,arm,'trace'),'all_four_overlap_fraction',100);ax.scatter(v,j+np.linspace(-.10,.10,len(v)),s=22,c=COL[arm]);ax.plot([min(v),max(v)],[j,j],c=COL[arm],lw=1);ax.plot([np.median(v)]*2,[j-.22,j+.22],c=COL[arm],lw=2);ax.text(np.median(v)+1,j+.20,f'{np.median(v):.2f}%',fontsize=8.5,color=COL[arm]);register('B-full-overlap-'+arm,rows(2,arm,'trace'),'all_four_overlap_fraction')
ax.set(xlim=(-2,59),ylim=(-.5,1.6),yticks=[0,1],yticklabels=['EEVDF','scx_cohort'],xlabel='All four / entire capture (%)',title='Full-worker overlap');grid(ax,'x');ax.tick_params(axis='y',length=0)
fig.text(.5,.99,'Colored: workers; gray: tenants; white: other / idle. Scheduled residency from sched_switch events.',ha='center',va='top',fontsize=8.5)
save(fig,'overlap')

# 3. Simple allocation and useful-work bars; controls stay in the same compact rows.
fig,axs=plt.subplots(1,3,figsize=(7,2.40),gridspec_kw={'width_ratios':[1.10,1.10,.72]});fig.subplots_adjust(left=.115,right=.99,bottom=.21,top=.88,wspace=.72)
arms=['A0','E','Coff','Ctick'];names={'A0':'Worker\nstandalone','E':'EEVDF','Coff':'Shared-queue\nbaseline','Ctick':'scx_cohort'}
ax=axs[0]
for i,a in enumerate(arms):
 for key,off,hatch in [('worker_share',-.15,None),('competitor_share',.15,'////')]:
  v=vals(rows(1,a),key,100)
  if not len(v):continue
  ax.barh(i+off,np.median(v),height=.28,color=COL[a] if hatch is None else 'white',ec=COL[a],hatch=hatch,lw=.65)
  ax.plot([min(v),max(v)],[i+off]*2,c='black',lw=.6);ax.scatter(v,i+off+np.linspace(-.05,.05,len(v)),s=9,fc='white',ec=COL[a],lw=.6,zorder=3)
ax.set(yticks=range(4),yticklabels=[names[a] for a in arms],xlim=(0,105),xticks=[0,50,100],xlabel='Four-CPU capacity (%)',title='CPU allocation');ax.invert_yaxis();ax.tick_params(axis='y',length=0,labelsize=7.6);grid(ax,'x')
ax=axs[1];aa=['A0','E','Coff','Ctick']
for i,a in enumerate(aa):
 v=vals(rows(1,a),'worker_efficiency',1e-6);med=np.median(v);ax.barh(i,med,height=.55,color=COL[a],alpha=.83);ax.plot([min(v),max(v)],[i]*2,c='black',lw=.65);ax.scatter(v,i+np.linspace(-.10,.10,len(v)),s=14,fc='white',ec=COL[a],zorder=3,lw=.7);ax.text(max(v)+24,i,f'{med:.1f}',va='center',fontsize=7.6)
ax.set(yticks=range(4),yticklabels=[names[a] for a in aa],xlim=(-20,1200),xticks=[0,500,1000],xlabel='Million iterations / worker CPU-s',title='Computational efficiency');ax.invert_yaxis();ax.tick_params(axis='y',length=0,labelsize=7.6);grid(ax,'x')
ax=axs[2]
for i,a in enumerate(['C0','E','Ctick']):
 v=vals(rows(1,a),'competitor_rate',1e-9);med=np.median(v);ax.barh(i,med,height=.55,color=COL[a],alpha=.83);ax.plot([min(v),max(v)],[i]*2,c='black',lw=.65);ax.scatter(v,i+np.linspace(-.10,.10,len(v)),s=12,fc='white',ec=COL[a],lw=.7,zorder=3)
ax.set(yticks=[0,1,2],yticklabels=['Tenant\nstandalone','EEVDF','scx_cohort'],ylim=(-.6,2.6),xlim=(0,4.5),xticks=[0,2,4],xlabel='Billion iterations / s',title='Tenant throughput');ax.invert_yaxis();ax.tick_params(axis='y',length=0,labelsize=7.6);grid(ax,'x')
register('A-competitor-progress',[x for a in ['C0','E','Ctick'] for x in rows(1,a)],'competitor_rate')
for p,key in [('A-allocation-W','worker_share'),('A-allocation-C','competitor_share'),('A-efficiency','worker_efficiency')]:register(p,[x for a in arms for x in rows(1,a)],key)
save(fig,'efficiency')

# 4. Intuitive grouped CG completion and CPU-cost bars, small synthetic support.
fig,axs=plt.subplots(1,3,figsize=(7,2.25),gridspec_kw={'width_ratios':[1.1,1.1,.82]});fig.subplots_adjust(left=.07,right=.99,bottom=.19,top=.83,wspace=.52)
for panel,key,ylab,title,limit in [(0,'normalized_worker_rate','Standalone time / completion time','CG.B normalized completion rate',(0,.62)),(1,'worker_cpu_s','Kernel CPU-seconds to finish','CG.B CPU cost',(0,85))]:
 ax=axs[panel]
 for i,p in enumerate(['active','passive']):
  for j,a in enumerate(['eevdf','ctick']):
   v=vals(rows(3,a,'cg',p),key);x=i+(j-.5)*.30;med=np.median(v);ax.bar(x,med,width=.27,color=COL[a],alpha=.85);ax.plot([x]*2,[min(v),max(v)],c='black',lw=.65);ax.scatter(x+np.linspace(-.06,.06,5),v,s=16,fc='white',ec=COL[a],zorder=3,lw=.7);ax.text(x,max(v)+(.02 if panel==0 else 2),f'{med:.3f}' if panel==0 else f'{med:.1f}',ha='center',fontsize=8.3)
 if panel==1:
  for i,p in enumerate(['active','passive']):
   solo=vals(rows(3,'alone','cg',p),'worker_cpu_s');ax.hlines(np.median(solo),i-.39,i+.39,color=GREEN,ls='--',lw=1.2,zorder=4);ax.scatter(i+np.linspace(-.055,.055,5),solo,s=14,marker='s',fc='white',ec=GREEN,lw=.7,zorder=5)
 ax.set(xticks=[0,1],xticklabels=['Active','Passive'],ylim=limit,ylabel=ylab,title=title);grid(ax)
ax=axs[2]
for i,b in enumerate([1,4]):
 for j,a in enumerate(['E','Ctick']):
  v=vals(rows(b,a),'normalized_worker_rate');x=i+(j-.5)*.30;ax.bar(x,np.median(v),width=.27,color=COL[a],alpha=.85);ax.plot([x]*2,[min(v),max(v)],c='black',lw=.6);ax.scatter(x+np.linspace(-.06,.06,5),v,s=12,fc='white',ec=COL[a],zorder=3,lw=.7)
ax.set(xticks=[0,1],xticklabels=['Spin','Block'],ylim=(-.025,.58),ylabel='Worker rate / standalone rate',title='Synthetic workload');grid(ax)
fig.legend(handles=[Patch(fc=BLUE,label='EEVDF'),Patch(fc=ORANGE,label='scx_cohort'),Line2D([0],[0],color=GREEN,ls='--',marker='s',mfc='white',label='Standalone CG CPU cost')],loc='upper center',bbox_to_anchor=(.5,1.02),ncol=3,frameon=False,fontsize=8)
cg=[x for p in ['active','passive'] for a in ['eevdf','ctick'] for x in rows(3,a,'cg',p)];syn=[x for b in [1,4] for a in ['E','Ctick'] for x in rows(b,a)]
for p,rr,key in [('C-completion',cg,'normalized_worker_rate'),('C-CPU-cost',cg,'worker_cpu_s'),('C-CG-share-W',cg,'worker_share'),('C-CG-share-C',cg,'competitor_share'),('C-synthetic-rate',syn,'normalized_worker_rate'),('C-synthetic-share',syn,'worker_share')]:register(p,rr,key)
register('C-CPU-cost-solo',[x for p in ['active','passive'] for x in rows(3,'alone','cg',p)],'worker_cpu_s')
save(fig,'synchronization')

# 5. No detailed timing table in the plot. Formal audit assembly metric only.
import csv
S=list(csv.DictReader((H/'audit-supplement/results/assembly_per_capture.csv').open()))
fig,axs=plt.subplots(1,2,figsize=(7,2.25));fig.subplots_adjust(left=.085,right=.98,bottom=.20,top=.83,wspace=.37)
ax=axs[0];allrows=[]
for a in ['Ctick','Cboundary']:
 u=vals(rows(1 if a=='Ctick' else 5,a),'normalized_worker_rate');v=vals(rows(6,a),'normalized_worker_rate');allrows+=rows(1 if a=='Ctick' else 5,a)+rows(6,a)
 for i in range(5):ax.plot([0,1],[u[i],v[i]],c=COL[a],lw=.6,alpha=.25)
 ax.plot([0,1],[np.median(u),np.median(v)],c=COL[a],lw=2)
 for x,vs in [(0,u),(1,v)]:ax.scatter(x+np.linspace(-.035,.035,5),vs,s=20,fc='white',ec=COL[a],lw=.8,zorder=3)
ax.set(xticks=[0,1],xticklabels=['Aligned ticks','Staggered ticks'],xlim=(-.18,1.18),ylim=(.42,.53),ylabel='Worker rate / standalone rate',title='Throughput by tick condition');grid(ax)
register('D-throughput',allrows,'normalized_worker_rate')
ax=axs[1];conditions=[]
for i,boot in enumerate(['aligned','skewed']):
 for j,a in enumerate(['ctick','boundary']):
  condition=boot+'_'+a;rr=[r for r in S if r['condition']==condition];v=np.array([float(r['assembly_median_ns'])/1000 for r in rr]);x=i+(j-.5)*.30;med=np.median(v)
  ax.bar(x,med,width=.27,color=COL[a],alpha=.85);ax.plot([x]*2,[min(v),max(v)],c='black',lw=.7);ax.scatter(x+np.linspace(-.06,.06,5),v,s=19,fc='white',ec=COL[a],lw=.8,zorder=3);ax.text(x,med/2 if med>100 else med+45,f'{med:.1f}' if med<10 else f'{med:.0f}',ha='center',va='center' if med>100 else 'baseline',color='white' if med>100 else 'black',fontsize=8.5)
  conditions.append({'condition':condition,'capture_ids':[r['capture_id'] for r in rr],'capture_medians_us':v.tolist(),'median_us':float(med),'success':sum(int(r['assembly_success']) for r in rr),'interrupted':sum(int(r['assembly_interrupted']) for r in rr),'right_censored':sum(int(r['assembly_right_censored']) for r in rr),'clipped_prefix_ns':[int(r['assembly_clipped_prefix_ns']) for r in rr]})
ax.set(xticks=[0,1],xticklabels=['Aligned ticks','Staggered ticks'],ylim=(-60,1180),yticks=[0,500,1000],ylabel='Assembly time (µs)',title='Worker assembly time (exploratory)');grid(ax)
fig.legend(handles=[Patch(fc=ORANGE,label='Ctick: local tick enforcement'),Patch(fc=PURPLE,label='Cboundary: explicit boundary preemption (-b)')],loc='upper center',bbox_to_anchor=(.5,1.02),ncol=2,frameon=False,fontsize=8.4)
M['panels']['D-assembly']={'exploratory':True,'source':'audit-supplement/scripts/02_assembly.py','definition':'End of maximal N=0 run to first N=4; interrupted on return0; right-censored at capture end; clipped prefix opens no episode','conditions':conditions,'not_metrics':['window-relative enforcement delay','phase-relative skew','stale-kick proof'],'supplement':'audit-supplement/results/assembly_episodes.csv'}
save(fig,'tick-interaction')
(H/'panel-to-run.json').write_text(json.dumps(M,indent=2)+'\n')
print('v6 editorial selection and labels: five PDFs, cell medians checked, pooled occupancy sums100%, formal audit metric.')
