#!/usr/bin/env python3
"""Independent bigint outcomes + selected helper trace, original conflict checks."""
import json,re,subprocess,sys,tempfile
from pathlib import Path
MIN,MAX=-(1<<63),(1<<63)-1
def run(exe,*args,ok=True):
 p=subprocess.run([exe,'typed',*map(str,args)],capture_output=True,timeout=30)
 if ok: assert p.returncode==0,(args,p.stderr);return p.stdout
 assert p.returncode!=0 and not p.stdout,(args,p.stdout,p.stderr);return p.stderr.decode()
def main(new,old):
 c=dict(vm=0,trap=0,selected_helpers=0,native=0,prior_wire=0,opened_refusals=0,ownership_refusal=0,other_invalid=0,resource_limits=0)
 with tempfile.TemporaryDirectory() as d:
  d=Path(d);src=d/'p.dur';ir=d/'p.durir';rec=d/'recover.dur'
  cases=[
   ('mut int x=n;if(b){mut ref int p=mut ref x;*p=*p+22;return *p;}else{ref int p=ref x;return 1/(*p-20);}',lambda n,b:[n+22] if b else [n-20],True),
   ('mut int x=n;mut ref int p=mut ref x;if(b){ref int q=ref p;int old=*q;*p=old+2;return x;}else{ref int q=ref p;return *q;}',lambda n,b:[n+2] if b else [n],False),
   ('mut int x=n;if(b){{mut int y=22;mut ref int p=mut ref y;*p=*p+x;return *p;}}else{return x;}',lambda n,b:[n+22] if b else [n],False),
   ('int x=n;if(b){ref int p=ref x;int old=*p;return old-1;}else{mut int y=x;mut ref int p=mut ref y;*p=*p+1;return y;}',lambda n,b:[n-1] if b else [n+1],False),
  ]
  for body,oracle,divide in cases:
   src.write_text('int f(int n,bool b){'+body+'}int main(){return f(1,true);}')
   ir.write_bytes(run(new,'ir',src));rec.write_bytes(run(new,'recover',ir));run(old,'ir',src,ok=False);c['opened_refusals']+=1
   for n in [MIN,MIN+1,-42,0,1,19,20,21,42,MAX-22,MAX-1,MAX]:
    for b in (True,False):
     expect=oracle(n,b)
     for f in (src,ir,rec):
      result=json.loads(run(new,'run',f,'--function','f','--arg',n,'--arg',str(b).lower(),'--trace',128))
      # Recovery preserves helper definitions and calls.
      entries=[e for e in result['trace'] if e['function'].startswith('genesis_loan_arm_') and e['pc']==0 and e['phase']=='before'];assert len(entries)==1 and entries[0]['function'].endswith('_0' if b else '_1'),entries;c['selected_helpers']+=1
      if any(not MIN<=a<=MAX for a in expect):assert result['trap']['kind']=='overflow';c['trap']+=1
      elif divide and not b and expect[0]==0:assert result['trap']['kind']=='division_by_zero';c['trap']+=1
      else:
       ans=(1 if expect[0]==1 else -1 if expect[0]==-1 else 0) if divide and not b else expect[-1]
       assert result['value']=={'int':str(ans)},(n,b,result,ans);c['vm']+=1
  for s in ['int main(){return 42;}','int main(){mut int x=20;mut ref int p=mut ref x;*p=*p+22;return x;}','int main(){int x=21;ref int p=ref x;ref int q=ref p;return *p+*q;}','int main(){mut int x=20;{mut ref int p=mut ref x;*p=*p+22;}return x;}']:
   src.write_text(s);assert run(new,'ir',src)==run(old,'ir',src);c['prior_wire']+=1
  for n,b in [(-7,True),(0,False),(42,True),(20,False)]:
   src.write_text('int f(int n,bool b){'+cases[1][0]+'}int main(){return f('+str(n)+','+str(b).lower()+');}')
   for lang,cmd,suffix in [('c',['cc','-std=c11','-O2'],'c'),('rust',['rustc','--edition=2021','-O'],'rs')]:
    p=d/f'out.{suffix}';p.write_bytes(run(new,'convert',src,'--to',lang));exe=d/f'exe_{suffix}';subprocess.run(cmd+[str(p),'-o',str(exe)],check=True,capture_output=True,timeout=30);assert subprocess.check_output([exe],timeout=5).decode().strip()==str(n+2 if b else n);c['native']+=1
  for body,expected in [('if(false){mut ref int p=mut ref x;x=42;return *p;}else{return 42;}',('x','mut ref x')),('mut ref int p=mut ref x;if(false){ref int q=ref p;*p=42;return *q;}else{return 42;}',('*p','ref p')),('if(false){ref int p=ref x;{x=42;return *p;}}else{return 42;}',('x','ref x'))]:
   s='int main(){mut int x=20;'+body+'}';src.write_text(s);err=run(new,'ir',src,ok=False);assert 'DUR-O002' in err,err
   ranges=re.findall(r'<source>:(\d+)\.\.(\d+):',err);assert tuple(s[int(a):int(b)] for a,b in ranges)==expected,(err,expected);c['ownership_refusal']+=1
  for s in ['int main(){int x=1;if(true){ref int p=ref x;}return *p;}','int main(){int x=1;if(true){int x=42;ref int p=ref x;return *p;}else{return 0;}}','int main(){mut int x=1;if(true){mut ref int p=mut ref x;mut ref int q=mut ref p;return *q;}else{return 0;}}','int main(){int x=42;if(true){if(true){ref int p=ref x;return *p;}else{return 0;}}else{return 0;}}']:
   src.write_text(s);run(new,'ir',src,ok=False);c['other_invalid']+=1
  def with_captures(n):
   return 'int f(bool b){'+''.join(f'int x{i}={i};' for i in range(n))+'if(b){ref int p=ref x0;return *p;}else{return 42;}}int main(){return f(false);}'
  src.write_text(with_captures(15));assert json.loads(run(new,'run',src))['value']=={'int':'42'};c['resource_limits']+=1
  src.write_text(with_captures(16));assert 'capture limit' in run(new,'ir',src,ok=False);c['resource_limits']+=1
  def with_sites(n):
   return ''.join(f'int f{i}(bool b){{int x=42;if(b){{ref int p=ref x;return *p;}}else{{return x;}}}}' for i in range(n))+'int main(){return f0(true);}'
  src.write_text(with_sites(4));assert json.loads(run(new,'run',src))['value']=={'int':'42'};c['resource_limits']+=1
  src.write_text(with_sites(5));assert 'helper limit' in run(new,'ir',src,ok=False);c['resource_limits']+=1
 print(c)
if __name__=='__main__':main(*sys.argv[1:])
