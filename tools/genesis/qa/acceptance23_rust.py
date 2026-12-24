#!/usr/bin/env python3
"""Independent Rust lazy source native/VM compatibility probes."""
import argparse,subprocess,tempfile,pathlib,itertools,json
p=argparse.ArgumentParser(description=__doc__)
p.add_argument("dur",type=pathlib.Path)
p.add_argument("reference",type=pathlib.Path)
p.add_argument("--rustc",default="rustc")
a=p.parse_args()
DUR=a.dur.resolve(strict=True)
BASE=a.reference.resolve(strict=True)
RUST=a.rustc
def call(*args,ok=True):
 p=subprocess.run([str(x) for x in args],capture_output=True,text=True,timeout=60)
 assert (p.returncode==0)==ok,(args,p.returncode,p.stdout,p.stderr)
 if not ok: assert p.stdout=='',(args,p.stdout,p.stderr)
 return p.stdout
count=0
with tempfile.TemporaryDirectory() as d:
 d=pathlib.Path(d)
 src='''fn inv(a:bool)->bool{!a}
fn both(a:bool,b:bool,c:bool)->bool{a && inv(b) && c}
fn either(a:bool,b:bool,c:bool)->bool{return a || inv(b) || c;}
fn mixed(a:bool,b:bool,c:bool)->bool{!a == b || b && c}
fn nested(a:bool,b:bool,c:bool)->bool{!(a || (b && !c))}
fn terminal(a:bool,b:bool,c:bool)->bool{if a && inv(b){return b || c;}else{!c || (a && b)}}
fn cond(a:bool,b:bool,c:bool)->i64{if a||b&&c{42i64}else{0i64}}
fn main()->i64{cond(false,true,true)}
'''
 fnames=['both','either','mixed','nested','terminal','cond']
 grid=list(itertools.product([False,True],repeat=3))
 p=d/'fragment.rs';p.write_text(src)
 # Prior source-only grammar rejects lazy syntax, no false assumption of prior support.
 if 'Bool returns only' in json.loads(call(BASE,'typed','capabilities')).get('source',''):
  assert call(BASE,'typed','import-source',p,'--from','rust')==call(DUR,'typed','import-source',p,'--from','rust');count+=1
 else:
  call(BASE,'typed','import-source',p,'--from','rust',ok=False);count+=1
 dur=d/'fragment.dur';dur.write_text(call(DUR,'typed','import-source',p,'--from','rust'))
 native=d/'host.rs';native.write_text(src.replace('fn main()', 'fn fragment_main()')+'\nfn main(){\n'+''.join('println!("{}",'+f+'('+','.join(str(a).lower() for a in args)+'));\n' for f in fnames for args in grid)+'assert_eq!(fragment_main(),42);\n}')
 exe=d/'host';call(RUST,'--edition=2024',native,'-o',exe)
 expected=call(exe).splitlines()
 got=[]
 for f in fnames:
  for args in grid:
   argv=list(itertools.chain.from_iterable(('--arg',str(a).lower()) for a in args))
   data=json.loads(call(DUR,'typed','run',dur,'--function',f,*argv,'--trace','256'))
   val=data['value'];got.append(str(val.get('bool',val.get('int'))).lower());count+=1
   if f in ('both','either'):
    assert any(e['function']=='inv' for e in data['trace']) == (args[0] if f=='both' else not args[0]),(f,args,data)
    count+=1
 assert got==expected,(got,expected);count+=len(expected)
 assert json.loads(call(DUR,'typed','run',dur))['value']['int']=='42';count+=1
 for bad in [
   'fn f(a:bool,b:bool)->bool{let y:bool=a && b;y} fn main()->i64{0i64}',
   'fn f(a:bool)->bool{a} fn g(a:bool,b:bool)->bool{f(a||b)} fn main()->i64{0i64}',
   'fn f(a:bool,b:bool)->bool{(a&&b)==true} fn main()->i64{0i64}',
   'fn f(a:bool,b:bool)->bool{true!=(a||b)} fn main()->i64{0i64}',
   'fn f(a:bool,b:bool)->bool{a&b} fn main()->i64{0i64}',
   'fn f(a:bool,b:bool)->bool{a&&1i64} fn main()->i64{0i64}',
   'fn f(a:bool,b:bool)->bool{a&&||b} fn main()->i64{0i64}',
   'fn main()->i64{true&&false}',
   'fn f()->bool{'+'&&'.join(['true']*17)+'} fn main()->i64{0i64}',
 ]:
  p.write_text(bad)
  call(DUR,'typed','import-source',p,'--from','rust',ok=False);count+=1
  out=d/'existing.dur';out.write_text('leave me')
  call(DUR,'typed','import-source',p,'--from','rust','--out',out,ok=False)
  assert out.read_text()=='leave me';count+=1
 for old in [
  'fn flip(x:bool)->bool{!x} fn main()->i64{0i64}',
  'fn eq(a:bool,b:bool)->bool{a==b} fn main()->i64{if eq(false,false){1i64}else{2i64}}',
  'fn main()->i64{let b:bool=true; if b{9223372036854775807i64}else{-9223372036854775808i64}}',
 ]:
  p.write_text(old)
  old_dur=call(BASE,'typed','import-source',p,'--from','rust')
  new_dur=call(DUR,'typed','import-source',p,'--from','rust')
  assert old_dur==new_dur;count+=1
  dur.write_text(old_dur);assert call(BASE,'typed','ir',dur)==call(DUR,'typed','ir',dur);count+=1
print(f'Independent Rust lazy native/CLI checks: {count}/{count}')
