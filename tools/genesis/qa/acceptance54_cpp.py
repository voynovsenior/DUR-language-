#!/usr/bin/env python3
"""Independent strict C++17 Morph qualification, including trap kinds and UBSan."""
import argparse, hashlib, itertools, json, pathlib, random, subprocess, tempfile
from expected_js_wrapper_delta import expected_export
P=pathlib.Path
MIN=-(1<<63);MAX=(1<<63)-1
class Trap(Exception): pass
def checked(n):
 if not MIN<=n<=MAX:raise Trap('overflow')
 return n
def div(a,b):
 if b==0:raise Trap('division_by_zero')
 if a==MIN and b==-1:raise Trap('overflow')
 q=abs(a)//abs(b)
 return -q if (a<0)!=(b<0) else q
def shift(a,b,left):
 if not 0<=b<=63:raise Trap('invalid_shift')
 return checked(a<<b) if left else a>>b
def calc(name,args,mut):
 try:
  if len(args)==2:a,b=args
  if len(args)==1:a,=args
  if name=='add':v=checked(a+b)
  elif name=='sub':v=checked(a-b)
  elif name=='mul':v=checked(a*b)
  elif name=='divi':v=div(a,b)
  elif name=='remi':v=a-div(a,b)*b
  elif name=='band':v=a&b
  elif name=='bor':v=a|b
  elif name=='bxor':v=a|b if mut else a^b
  elif name=='bnot':v=~a
  elif name=='shl':v=shift(a,b,True)
  elif name=='shr':v=shift(a,b,False)
  elif name=='neg':v=checked(-a)
  elif name in ('eq','beq'):v=a==b
  elif name in ('ne','bne'):v=a!=b
  elif name=='lt':v=a<b
  elif name=='le':v=a<=b
  elif name=='gt':v=a>b
  elif name=='ge':v=a>=b
  elif name=='bnotbool':v=not a
  elif name=='lazyand':v=a and div(1,b)>0
  elif name=='lazyor':v=a or div(1,b)>0
  elif name=='pick':
   flag,a,b=args
   v=checked(a+b) if flag else div(a,b)
  elif name=='eager':v=checked(checked(a+1)+div(1,b))
  elif name=='unused':checked(a+1);v=42
  elif name=='mixed':
   flag,seed=args
   x=seed
   for i in range(-1,2):x^=i
   x=x^13 if flag else x&-9
   for j in range(1,3):x^=j
   v=x
  elif name=='main':v=42
  else:raise AssertionError(name)
  return ['bool',v] if type(v) is bool else ['i64',str(v)]
 except Trap as e:return ['trap',str(e)]
def invoke(*args):return subprocess.check_output(args,timeout=120)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def native_driver(rows):
    signatures={}
    for name,args in rows:
        signature=tuple(type(a) for a in args)
        if name in signatures: assert signatures[name]==signature
        signatures[name]=signature
    lines=['#define DUR_GENESIS_NO_MAIN','#include "module.cpp"','#include <string>',
           'using namespace dur_genesis;',
           'void output_value(I64 v){std::cout << "i64:" << v << "\\n";}',
           'void output_value(bool v){std::cout << "bool:" << (v ? "true":"false") << "\\n";}',
           'int main(){std::string name;while(std::cin>>name){try{']
    for pos,(name,types) in enumerate(signatures.items()):
        lines.append(('if' if pos==0 else 'else if')+'(name=="'+name+'"){')
        for n,t in enumerate(types):
            lines.append(('bool' if t is bool else 'I64')+f' a{n}{{}};if(!(std::cin>>a{n}))return 2;')
        args=', '.join(f'a{n}' for n in range(len(types)))
        lines.append(f'output_value(dur_fn_{name}({args}));}}')
    lines.extend(['else{return 3;}', '}catch(const DurTrap& trap){std::cout << "trap:" << trap.category() << "\\n";}} return 0;}'])
    return '\n'.join(lines)+'\n'

def native_results(cxx,driver,rows,d,mode):
    exe=d/'native'
    invoke(cxx,'-std=c++17','-pedantic-errors','-Wall','-Wextra','-Werror','-fsanitize=undefined','-fno-sanitize-recover=all',mode,driver,'-o',exe)
    data=''.join(name+' '+ ' '.join(str(int(v)) if type(v) is bool else str(v) for v in args)+'\n' for name,args in rows)
    raw=subprocess.run([exe],input=data,text=True,capture_output=True,timeout=120)
    assert raw.returncode==0 and not raw.stderr,(raw.returncode,raw.stderr)
    results=[]
    for line in raw.stdout.splitlines():
        kind,value=line.split(':',1)
        results.append([kind,value=='true' if kind=='bool' else value])
    return results

def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','cxx'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument("--allow-js-realpath-delta",action="store_true")
 p=ap.parse_args();c,b,cxx=(q.resolve() for q in (p.candidate,p.baseline,p.cxx))
 root=P(__file__).resolve().parents[3];src=root/'examples/genesis/typed_javascript_demo.dur';text=src.read_text()
 rng=random.Random(53081);edge=[MIN,MIN+1,-64,-1,0,1,2,63,64,MAX-1,MAX]
 pairs=list(itertools.product(edge,repeat=2))+[(rng.randint(MIN,MAX),rng.randint(MIN,MAX)) for _ in range(24)]
 rows=[(name,args) for name in ('add','sub','mul','divi','remi','band','bor','bxor','shl','shr','eq','ne','lt','le','gt','ge') for args in pairs]
 rows += [(name,(n,)) for name in ('bnot','neg','unused') for n in edge]
 rows += [(name,(a,b)) for name in ('beq','bne') for a,b in itertools.product((False,True),repeat=2)]
 rows += [('bnotbool',(a,)) for a in (False,True)]
 rows += [(name,(a,b)) for name in ('lazyand','lazyor','mixed') for a,b in itertools.product((False,True),edge)]
 rows += [('pick',(a,b,c)) for a in (False,True) for b,c in pairs]
 rows += [('eager',args) for args in pairs]+[('main',())]
 report=dict(candidate_sha256=digest(c),baseline_sha256=digest(b),cxx_version=invoke(cxx,'--version').decode().splitlines()[0],vectors_per_variant=len(rows),native_cpp_observations=0,vm_observations=0,legacy_exact_wire=0,legacy_exact_exports=0,negative_import_refusals=0,trap_kinds={})
 previous=[]
 with tempfile.TemporaryDirectory() as work:
  for f in sorted((root/'examples/genesis').glob('typed*.dur')):
   old=subprocess.run([b,'typed','ir',f],capture_output=True,timeout=120)
   if old.returncode:continue
   assert invoke(c,'typed','ir',f)==old.stdout,f
   report['legacy_exact_wire']+=1
   for lang in ('c','rust','python','go','javascript'):
    previous_bytes=invoke(b,'typed','convert',f,'--to',lang)
    expected_bytes=expected_export(previous_bytes,lang,p.allow_js_realpath_delta)
    assert invoke(c,'typed','convert',f,'--to',lang)==expected_bytes,(f,lang)
    if expected_bytes==previous_bytes:report['legacy_exact_exports']+=1
    else:report['expected_js_wrapper_delta']=report.get('expected_js_wrapper_delta',0)+1
  for mut in [False,True]:
   d=P(work)/str(int(mut));d.mkdir();f=d/'source.dur';wire=d/'source.durir';cpp=d/'module.cpp';drv=d/'driver.cpp'
   f.write_text(text.replace('return a^b;','return a|b;',1) if mut else text)
   invoke(c,'typed','ir',f,'--out',wire)
   source_cpp=invoke(c,'typed','convert',f,'--to','cpp')
   assert source_cpp==invoke(c,'typed','convert',wire,'--to','c++')
   cpp.write_bytes(source_cpp)
   drv.write_text(native_driver(rows))
   want=[calc(name,args,mut) for name,args in rows];previous.append(want)
   for mode in ('-O0','-O2'):
    native=native_results(cxx,drv,rows,d,mode)
    assert native==want,[(i,a,z) for i,(a,z) in enumerate(zip(native,want)) if a!=z][:8]
    report['native_cpp_observations']+=len(rows)
   for (name,args),expected in zip(rows,want):
    raw=json.loads(invoke(c,'typed','run',wire,'--function',name,*sum((['--arg',str(v).lower()] for v in args),[])))
    got=['trap',raw['trap']['kind']] if raw['outcome']=='trapped' else (['bool',raw['value']['bool']] if 'bool' in raw['value'] else ['i64',raw['value']['int']])
    assert got==expected,(name,args,got,expected)
    if got[0]=='trap':report['trap_kinds'][got[1]]=report['trap_kinds'].get(got[1],0)+1
   report['vm_observations']+=len(rows)
   entry=d/'entry'
   invoke(cxx,'-std=c++17','-pedantic-errors','-Wall','-Wextra','-Werror','-O2',cpp,'-o',entry)
   assert invoke(entry)==b'42\n'
   for args in [('import-source',cpp,'--from','cpp'),('import',cpp,'--from','c++','--ir',wire)]:
    dest=d/'bad.dur'
    rc=subprocess.run([c,'typed',*args,'--out',dest],capture_output=True)
    assert rc.returncode!=0 and not dest.exists();report['negative_import_refusals']+=1
 report['intended_mutations']=sum(a!=b for a,b in zip(*previous));assert report['intended_mutations']>0
 assert set(report['trap_kinds'])=={'overflow','division_by_zero','invalid_shift'}
 print(json.dumps(report,indent=2))
if __name__=='__main__':main()
