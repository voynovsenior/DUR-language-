#!/usr/bin/env python3
"""Independent strict C11 and Rust 2024 source and exact metadata probes."""
import argparse, subprocess, tempfile, pathlib, itertools, json
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("dur",type=pathlib.Path)
parser.add_argument("--rustc",default="rustc")
args=parser.parse_args()
DUR=args.dur.resolve(strict=True)
RUST=args.rustc
def call(*args,ok=True):
 p=subprocess.run([str(x) for x in args],capture_output=True,text=True,timeout=60)
 if ok: assert p.returncode==0,(args,p.stderr)
 else: assert p.returncode!=0 and not p.stdout,(args,p.returncode,p.stdout,p.stderr)
 return p.stdout
count=0
with tempfile.TemporaryDirectory() as d:
 d=pathlib.Path(d)
 cases=[
 ('c','''#include <stdbool.h>
bool inv(bool x) { return !x; }
bool probe(bool a, bool b, bool c) { const bool t = inv(a); if ((t == b) != c) { return !b == c; } else { return a == inv(c); } }
int main(void) { return 7; }
'''),
 ('rust','''fn inv(x: bool) -> bool { !x }
fn probe(a: bool, b: bool, c: bool) -> bool { let t: bool = inv(a); if (t == b) != c { !b == c } else { return a == inv(c); } }
fn edge(a: i64) -> bool { a == -9223372036854775808i64 }
fn main() -> i64 { 7i64 }
''')]
 grid=list(itertools.product([False,True],repeat=3))
 for lang,src in cases:
  ext='c' if lang=='c' else 'rs'; path=d/f'fragment.{ext}';path.write_text(src)
  dur=d/f'{lang}.dur';dur.write_text(call(DUR,'typed','import-source',path,'--from',lang))
  vals=[]
  for args in grid:
   argv=list(itertools.chain.from_iterable(('--arg',str(a).lower()) for a in args))
   vals.append(json.loads(call(DUR,'typed','run',dur,'--function','probe',*argv))['value']['bool']);count+=1
  native=d/f'host.{ext}'; exe=d/f'host-{lang}'
  if lang=='c':
   native.write_text('#include <stdio.h>\n'+src.replace('int main(void)','int fragment_main(void)')+'\nint main(void){\n'+''.join('printf("%d\\n",probe('+','.join(str(a).lower() for a in args)+'));\n' for args in grid)+'return 0;\n}')
   call('cc','-std=c11','-pedantic-errors','-Wall','-Wextra','-Werror','-Wno-parentheses',native,'-o',exe)
  else:
   native.write_text(src.replace('fn main()', 'fn fragment_main()')+'\nfn main(){\n'+''.join('println!("{}",probe('+','.join(str(a).lower() for a in args)+'));\n' for args in grid)+'assert_eq!(fragment_main(),7);assert!(edge(i64::MIN));assert!(!edge(i64::MAX));\n}')
   call(RUST,'--edition=2024',native,'-o',exe)
   for value in [-9223372036854775808,9223372036854775807]:
    actual=json.loads(call(DUR,'typed','run',dur,'--function','edge','--arg',value))['value']['bool']
    assert actual==(value<0);count+=1
  actual=[x in ('1','true') for x in call(exe).split()]
  assert actual==vals,(lang,actual,vals);count+=len(vals)
  assert json.loads(call(DUR,'typed','run',dur))['value']['int']=='7';count+=1
 badc=[
  '#include <stdbool.h>\nbool f(bool x){const bool y=y;return y;} int main(void){return 0;}',
  '#include <stdbool.h>\nbool f(bool x){return 2;} int main(void){return 0;}',
  '#include <stdbool.h>\nbool f(bool x){return x==1;} int main(void){return 0;}',
  '#include <stdbool.h>\nbool f(bool x){return f(x);} int main(void){return 0;}',
  '#include <stdbool.h>\nbool f(bool x){return g(x);} bool g(bool x){return x;} int main(void){return 0;}',
  '#include <stdbool.h>\nbool printf(bool x){return x;} int main(void){return 0;}',
  '#include <stdbool.h>\nbool f(bool x){return x;} int main(void){return 077;}',
  '#include <stdbool.h>\nbool f(bool x){return x;} int main(void){return 32768;}',
  '#include <stdbool.h>\n#define x false\nbool f(bool x){return x;} int main(void){return 0;}',
  '#include <stdbool.h>\nbool f(bool x){return x;} int main(void){return 0;}\\\n',
  '#include <stdbool.h>\nbool f(bool x){return x;} int main(void){return 0;}/*??=*/',
 ]
 badrs=[
  'fn f(x: bool)->bool{let y:bool=y;y} fn main()->i64{0i64}',
  'fn f(x: i64)->i64{!x} fn main()->i64{0i64}',
  'fn f(x: bool)->bool{x == true != false} fn main()->i64{0i64}',
  'fn f(x: bool)->bool{let x:bool=false;x} fn main()->i64{0i64}',
  'fn f(x: bool)->bool{f(x)} fn main()->i64{0i64}',
  'fn f(x: bool)->bool{x} fn g(f:bool)->bool{f(true)} fn main()->i64{0i64}',
  'fn main()->i64{9223372036854775808i64}',
  'fn main()->i64{-9223372036854775809i64}',
  'fn main()->i64{0}', 'fn main()->i64{0_i64}',
  '///doc\nfn main()->i64{0i64}', '#[allow(dead_code)]\nfn main()->i64{0i64}',
 ]
 for lang, bad in [('c',badc),('rust',badrs)]:
  ext='c' if lang=='c' else 'rs'; p=d/f'bad.{ext}'
  for src in bad:
   p.write_text(src); out=d/'existing.dur';out.write_text('leave me')
   call(DUR,'typed','import-source',p,'--from',lang,'--out',out,ok=False)
   assert out.read_text()=='leave me'
   if lang=='rust' and src=='fn f(x: i64)->i64{!x} fn main()->i64{0i64}':
    # Explicitly admitted Phase30 signed bitwise expression; no-clobber
    # remains a hard gate, then require actual new typed VM result.
    positive=d/'admitted-rust-i64.dur';positive.write_text(call(DUR,'typed','import-source',p,'--from',lang))
    assert json.loads(call(DUR,'typed','run',positive,'--function','f','--arg',42))['value']['int']=='-43';count+=1
   else:
    call(DUR,'typed','import-source',p,'--from',lang,ok=False);count+=1
 src=d/'meta.dur';src.write_text('bool f(bool x){return !x;} int main(){if(f(false)){return 7;}else{return 1;}}')
 ir=d/'meta.durir';ir.write_text(call(DUR,'typed','ir',src))
 for lang,ext in [('c','c'),('rust','rs'),('python','py'),('go','go')]:
  target=d/f'meta.{ext}'; target.write_text(call(DUR,'typed','convert',src,'--to',lang))
  recovered=d/f'recovered-{lang}.dur';recovered.write_text(call(DUR,'typed','import',target,'--from',lang,'--ir',ir))
  assert json.loads(call(DUR,'typed','run',recovered))['value']['int']=='7';count+=1
  target.write_text(target.read_text()+'\n');call(DUR,'typed','import',target,'--from',lang,'--ir',ir,ok=False);count+=1
print(f'Independent foreign and metadata acceptance checks: {count}/{count}')
