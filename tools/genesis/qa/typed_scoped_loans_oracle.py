#!/usr/bin/env python3
"""Independent checked arithmetic and lexical-loan differential; not a proof."""
import json,re,subprocess,sys,tempfile
from pathlib import Path
MIN,MAX=-(1<<63),(1<<63)-1
def run(exe,*args,ok=True):
 p=subprocess.run([exe,'typed',*map(str,args)],capture_output=True,timeout=30)
 if ok: assert p.returncode==0,(args,p.stderr);return p.stdout
 assert p.returncode!=0 and not p.stdout,(args,p.stdout,p.stderr);return p.stderr.decode()
def main(new,old):
 c=dict(vm=0,trap=0,native=0,prior_wire=0,opened_refusals=0,ownership_refusal=0,other_invalid=0)
 with tempfile.TemporaryDirectory() as d:
  d=Path(d);src=d/'p.dur';ir=d/'p.durir';rec=d/'recover.dur'
  cases=[
   ('mut int x=n;{mut ref int p=mut ref x;*p=*p+22;}return x;',lambda n:[n+22]),
   ('mut int x=n;mut ref int p=mut ref x;{ref int q=ref p;int old=*q;*p=old+2;}return *p;',lambda n:[n+2]),
   ('mut int x=n;{mut ref int p=mut ref x;{ref int q=ref p;int old=*q;*p=old+2;}}return x;',lambda n:[n+2]),
   ('mut int x=n;{mut int y=21;mut ref int p=mut ref y;*p=*p+1;x=x+*p;}return x;',lambda n:[n+22]),
   ('mut int x=n;{mut ref int p=mut ref x;*p=*p+2;}{ref int p=ref x;return *p;}',lambda n:[n+2]),
   ('mut int x=n;{mut ref int p=mut ref x;*p=*p+1;}{mut ref int p=mut ref x;*p=*p-2;}return x;',lambda n:[n+1,n-1]),
   ('mut int x=n;{ref int p=ref x;int old=*p;x=old+1;}{ref int q=ref x;return *q;}',lambda n:[n+1]),
  ]
  for body,oracle in cases:
   src.write_text('int f(int n){'+body+'}int main(){return f(1);}')
   ir.write_bytes(run(new,'ir',src));rec.write_bytes(run(new,'recover',ir));run(old,'ir',src,ok=False);c['opened_refusals']+=1
   for n in [MIN,MIN+1,-42,0,1,42,MAX-22,MAX-1,MAX]:
    expect=oracle(n)
    for f in (src,ir,rec):
     result=json.loads(run(new,'run',f,'--function','f','--arg',n))
     if any(not MIN<=a<=MAX for a in expect):assert result['trap']['kind']=='overflow';c['trap']+=1
     else:assert result['value']=={'int':str(expect[-1])};c['vm']+=1
  for s in ['int main(){return 42;}','int main(){mut int x=20;mut ref int p=mut ref x;*p=*p+22;return x;}','int main(){int x=21;ref int p=ref x;ref int q=ref p;return *p+*q;}','int main(){mut int x=20;{int y=22;x=x+y;}return x;}']:
   src.write_text(s);assert run(new,'ir',src)==run(old,'ir',src);c['prior_wire']+=1
  for n in [-7,0,42]:
   src.write_text('int main(){'+cases[5][0].replace('=n;','='+str(n)+';')+'}')
   for lang,cmd,suffix in [('c',['cc','-std=c11','-O2'],'c'),('rust',['rustc','--edition=2021','-O'],'rs')]:
    p=d/f'out.{suffix}';p.write_bytes(run(new,'convert',src,'--to',lang));exe=d/f'exe_{suffix}';subprocess.run(cmd+[str(p),'-o',str(exe)],check=True,capture_output=True,timeout=30);assert subprocess.check_output([exe],timeout=5).decode().strip()==str(n-1);c['native']+=1
  for body,expected in [('{mut ref int p=mut ref x;x=42;return *p;}',('x','mut ref x')),('mut ref int p=mut ref x;{ref int q=ref p;*p=42;return *q;}',('*p','ref p')),('{ref int p=ref x;{x=42;return *p;}}',('x','ref x'))]:
   s='int main(){mut int x=20;'+body+'}';src.write_text(s);err=run(new,'ir',src,ok=False);assert 'DUR-O002' in err,err
   ranges=re.findall(r'<source>:(\d+)\.\.(\d+):',err);assert tuple(s[int(a):int(b)] for a,b in ranges)==expected,(err,expected);c['ownership_refusal']+=1
  for s in ['int main(){int x=1;{ref int p=ref x;}return *p;}','int main(){int x=1;{ref int p=ref x;int q=*p;}return *p;}','int main(){mut int x=1;{mut ref int p=mut ref x;mut ref int q=mut ref p;return *q;}}','int main(){int x=42;{{{{{ref int p=ref x;return *p;}}}}}}']:
   src.write_text(s);run(new,'ir',src,ok=False);c['other_invalid']+=1
 print(c)
if __name__=='__main__':main(*sys.argv[1:])
