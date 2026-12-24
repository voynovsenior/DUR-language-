#!/usr/bin/env python3
"""Independent Go source-only import/native/CLI probes."""
import argparse,os,subprocess,tempfile,pathlib,itertools,json
p=argparse.ArgumentParser(description=__doc__)
p.add_argument("dur",type=pathlib.Path)
p.add_argument("reference",type=pathlib.Path)
p.add_argument("--go",type=pathlib.Path,required=True)
a=p.parse_args()
DUR=a.dur.resolve(strict=True)
BASE=a.reference.resolve(strict=True)
GO=a.go.resolve(strict=True)
env={**os.environ,'GOTOOLCHAIN':'local','GOPROXY':'off','GOSUMDB':'off','GO111MODULE':'off','GOCACHE':'/tmp/genesis-go-native-cache','GOPATH':'/tmp/genesis-go-native-path','CGO_ENABLED':'0'}
def call(*args,ok=True):
 p=subprocess.run([str(x) for x in args],capture_output=True,text=True,env=env,timeout=60)
 assert (p.returncode==0)==ok,(args,p.returncode,p.stdout,p.stderr)
 if not ok: assert p.stdout=='',(args,p.stdout,p.stderr)
 return p.stdout
count=0
with tempfile.TemporaryDirectory() as td:
 d=pathlib.Path(td)
 src='''package main
func inv(a bool) bool {return !a}
func both(a bool,b bool,c bool) bool {return a && inv(b) && c}
func either(a bool,b bool,c bool) bool {return a || inv(b) || c;}
func mixed(a bool,b bool,c bool) bool {
    var v bool = !a == b
    return v || b && c
}
func nested(a bool,b bool,c bool) bool {return !(a || (b && !c))}
func terminal(a bool,b bool,c bool) bool {
    if a && inv(b) {return b || c} else {return !c || (a && b)}
}
func cond(a bool,b bool,c bool) bool {
    if a || b &&
    c {return true} else {return false}
}
func main() int64 {
    if cond(false,true,true) {return -9223372036854775808} else {return 9223372036854775807}
}
'''
 fnames=['both','either','mixed','nested','terminal','cond']
 grid=list(itertools.product([False,True],repeat=3))
 p=d/'fragment.go';p.write_text(src)
 dur=d/'fragment.dur';dur.write_text(call(DUR,'typed','import-source',p,'--from','go'))
 native=d/'host.go'
 native.write_text(src.replace('package main\n','package main\nimport "fmt"\n',1).replace('func main()','func fragmentMain()')+'\nfunc main(){\n'+''.join('fmt.Println('+f+'('+','.join(str(a).lower() for a in args)+'))\n' for f in fnames for args in grid)+'fmt.Println(fragmentMain())\n}')
 exe=d/'host';call(GO,'build','-trimpath','-o',exe,native)
 expected=call(exe).splitlines()
 got=[]
 for f in fnames:
  for args in grid:
   argv=list(itertools.chain.from_iterable(('--arg',str(a).lower()) for a in args))
   data=json.loads(call(DUR,'typed','run',dur,'--function',f,*argv,'--trace','256'))
   got.append(str(data['value']['bool']).lower());count+=1
   if f in ('both','either'):
    assert any(e['function']=='inv' for e in data['trace']) == (args[0] if f=='both' else not args[0]),(f,args,data);count+=1
 main=json.loads(call(DUR,'typed','run',dur))['value']['int'];got.append(main);count+=1
 assert got==expected,(got,expected);count+=len(expected)
 # Unused locals and insertion edges must not be admitted. Independently
 # confirm these lexical forms are invalid in a host Go fragment.
 invalid=[
   'func f(a bool) bool {var x bool=true;return a}\nfunc main() int64{return 0}',
   'func f(a bool) bool {return\na}\nfunc main() int64{return 0}',
   'func f(a bool) bool {if a{return true}\nelse{return false}}\nfunc main() int64{return 0}',
   'func f(a bool) bool {return a}\nfunc main()\nint64{return 0}',
   'func f(a bool\n) bool{return a}\nfunc main() int64{return 0}',
   'func f(a bool,b bool) bool{return a\n&&b}\nfunc main() int64{return 0}',
   'func f(a bool) bool {return a} func main() int64{return 0}',
 ]
 for snippet in invalid:
  p.write_text('package main\n'+snippet)
  call(DUR,'typed','import-source',p,'--from','go',ok=False);count+=1
  native.write_text('package main\n'+snippet.replace('func main()', 'func fragmentMain()')+'\nfunc main(){}\n')
  call(GO,'build','-trimpath','-o',exe,native,ok=False);count+=1
 for bad in [
   'func f(a bool,b bool) bool{var x bool=a&&b;return x}\nfunc main() int64{return 0}',
   'func f(a bool) bool{return a}\nfunc g(a bool,b bool) bool{return f(a||b)}\nfunc main() int64{return 0}',
   'func f(a bool,b bool) bool{return (a&&b)==true}\nfunc main() int64{return 0}',
   'func f(a bool,b bool) bool{return a&b}\nfunc main() int64{return 0}',
   'func f(a bool) bool{return !1}\nfunc main() int64{return 0}',
   'func main() int64{return 9223372036854775808}',
   'func main() int64{return -9223372036854775809}',
   'func main() int64{return 042}',
   'func f() bool{return f()}\nfunc main() int64{return 0}',
   'func f() bool{return g()}\nfunc g() bool{return true}\nfunc main() int64{return 0}',
 ]:
  p.write_text('package main\n'+bad)
  call(DUR,'typed','import-source',p,'--from','go',ok=False);count+=1
  out=d/'existing.dur';out.write_text('leave me')
  call(DUR,'typed','import-source',p,'--from','go','--out',out,ok=False);assert out.read_text()=='leave me';count+=1
 # GO accepts CRLF, and explicit semicolon at top level; imported bytes equal.
 p.write_text('package main\nfunc main() int64{return 42}')
 normal=call(DUR,'typed','import-source',p,'--from','go')
 p.write_bytes(b'package main\r\nfunc main() int64{\r\nreturn 42\r\n}\r\n')
 assert call(DUR,'typed','import-source',p,'--from','go')==normal;count+=1
 p.write_text('package main;func main() int64{return 42;};')
 assert call(DUR,'typed','import-source',p,'--from','go')==normal;count+=1
 if BASE.exists():
  prior=json.loads(call(BASE,'typed','capabilities'))
  if 'go' in prior.get('source_import_languages',[]):
   assert call(BASE,'typed','import-source',p,'--from','go')==normal
  else:
   call(BASE,'typed','import-source',p,'--from','go',ok=False)
  count+=1
print(f'Independent Go native/CLI checks: {count}/{count}')
