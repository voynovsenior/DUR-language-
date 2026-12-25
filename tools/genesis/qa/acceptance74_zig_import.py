#!/usr/bin/env python3
"""Actual pinned Zig source-only checked scalar import, finite differential."""
import argparse,itertools,json,os,pathlib,random,subprocess,tempfile,sys
from acceptance65_project_morph import digest,invoke,typed,refusal
P=pathlib.Path
sys.path.insert(0,str(P(__file__).resolve().parents[1]))
import trinity_ir8 as tr
tr.BOOL_FNS={'compare','flags'}
MIN,MAX=-(1<<63),(1<<63)-1

def oracle(name,args,mut):
 if name in ('main','exact'):return 42
 if name=='bits':a,b=args;return (a&b)^(a|b)
 if name=='precedence':a,b=args;return ((a|b)&7)^3
 if name=='compare':a,b=args;return (a^b)>0 or a==b
 if name=='flags':a,b=args;return (not a) or b
 if name=='choose':f,a,b=args;return a^b if f else a&b
 if name=='mutable':f,x=args;y=x|17 if mut else x^17;y=y^9 if f else y&63;return y^5
 if name=='invert':return ~args[0]
 raise AssertionError(name)
def native(zig,cache,root,source,rows,generated):
 root.mkdir();f=root/'module.zig';f.write_text(source);drv=root/'driver.zig';sig={n:tuple(type(v) for v in aa) for n,aa in rows}
 lines=['const std=@import("std");','const d=@import("module.zig");','fn output(v:anytype) !void {','const writer=std.io.getStdOut().writer();','if(@TypeOf(v)==bool){try writer.print("bool:{}\\n", .{v});}else{try writer.print("i64:{d}\\n", .{v});}','}','pub fn main() !void {var buffer:[1024]u8=undefined;','const reader=std.io.getStdIn().reader();','while(try reader.readUntilDelimiterOrEof(&buffer,10)) |line| {','var row=std.mem.tokenizeScalar(u8,line,32); const name=row.next().?;']
 for pos,(name,types) in enumerate(sig.items()):
  lines.append(('if' if pos==0 else 'else if')+'(std.mem.eql(u8,name,"'+name+'")){')
  for n,t in enumerate(types):
   if t is bool:lines.append(f'const a{n}:bool=std.mem.eql(u8,row.next().?,"true");')
   else:lines.append(f'const a{n}:i64=try std.fmt.parseInt(i64,row.next().?,10);')
  target='try d.dur_fn_'+name if generated else 'd.'+name;lines.append('try output('+target+'('+','.join(f'a{n}' for n in range(len(types)))+'));}')
 lines+=['else{return error.InvalidHarnessInput;}','}}'];drv.write_text('\n'.join(lines)+'\n');data=''.join(n+(' '+' '.join(str(v).lower() for v in a) if a else '')+'\n' for n,a in rows);out=[]
 for mode in ('Debug','ReleaseSafe'):
  exe=root/('Driver'+mode);invoke(zig,'build-exe',drv,'-O',mode,'--cache-dir',root/'cache','--global-cache-dir',cache,'-femit-bin='+str(exe));r=subprocess.run([exe],input=data,text=True,capture_output=True,timeout=120);assert r.returncode==0 and not r.stderr,(r.returncode,r.stderr,r.stdout[:500]);v=[]
  for line in r.stdout.splitlines():
   t,x=line.split(':',1);v.append(int(x) if t=='i64' else x=='true');assert t in ('i64','bool') and (t!='bool' or x in ('true','false'))
  assert len(v)==len(rows);out.append(v)
 return out,f

def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','dur-cli','zig','cache','rustc','go'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument('--cc',default='cc');p=ap.parse_args();c,b,dur,zig,cache,rustc,go=(x.resolve() for x in (p.candidate,p.baseline,p.dur_cli,p.zig,p.cache,p.rustc,p.go));assert digest(zig)=='9df4f1d2eaa7c6ee7649d0e13853ad40deed5d94e643e9ff2a2bab52ffd9feee' and invoke(zig,'version').strip()==b'0.14.1';cache.mkdir(parents=True,exist_ok=True)
 ex=P(__file__).resolve().parents[3]/'examples/genesis';source=(ex/'import_zig_demo.zig').read_text();rng=random.Random(74081);edge=[MIN,MIN+1,-65,-1,0,1,2,63,64,MAX];pairs=list(itertools.product(edge,repeat=2))+[(rng.randint(MIN,MAX),rng.randint(MIN,MAX)) for _ in range(12)];rows=[(n,a) for n in ('bits','precedence','compare') for a in pairs]+[('choose',(f,a,b)) for f in (False,True) for a,b in pairs]+[('mutable',(f,a)) for f in (False,True) for a in edge]+[('invert',(a,)) for a in edge]+[('flags',a) for a in itertools.product((False,True),repeat=2)]+[('exact',()),('main',())];report={'candidate_sha256':digest(c),'baseline_sha256':digest(b),'dur_cli_sha256':digest(dur),'zig_version':'0.14.1','zig_sha256':digest(zig),'vectors_per_variant':len(rows),'native_original_zig':0,'native_reexport_zig':0,'vm':0,'native_reexport_c':0,'native_reexport_rust':0,'native_reexport_go':0,'native_reexport_python':0,'old_source_wire_exact':0,'old_ir_exact':0,'old_export_exact':0,'source_wire_roundtrip':0,'prior_route_refusals':0,'native_compiles':0,'negative_refusals':0,'native_syntax_controls':0,'native_wrap_controls':0,'mutant_changes_per_route':0,'unexpected':0,'proof':False}
 with tempfile.TemporaryDirectory() as td:
  d=P(td)
  for f in sorted(list((ex/'import').glob('typed*'))+[ex/'import_javascript_demo.mjs',ex/'import_typescript_demo.mts',ex/'JavaScalar.java',ex/'import_kotlin_demo.kt',ex/'import_csharp_demo.cs',ex/'import_swift_demo.swift']):
   lang={'.c':'c','.rs':'rust','.py':'python','.go':'go','.mjs':'js','.mts':'ts','.java':'java','.kt':'kotlin','.cs':'cs','.swift':'swift'}.get(f.suffix)
   if not lang:continue
   old=subprocess.run([b,'typed','import-source',f,'--from',lang],capture_output=True,timeout=120)
   if old.returncode:continue
   new=typed(c,'import-source',f,'--from',lang);assert new==old.stdout,f;out=d/'previous.dur';out.write_bytes(new);assert typed(c,'ir',out)==typed(b,'ir',out);report['old_source_wire_exact']+=1
  for f in sorted(ex.glob('typed*.dur')):
   old=subprocess.run([b,'typed','ir',f],capture_output=True,timeout=120)
   if old.returncode:continue
   assert typed(c,'ir',f)==old.stdout,f;report['old_ir_exact']+=1
   for lang in ('c','rust','python','go','javascript','cpp','typescript','java','wat','zig','kotlin','csharp','swift'):
    assert typed(c,'convert',f,'--to',lang)==typed(b,'convert',f,'--to',lang),(f,lang);report['old_export_exact']+=1
  for mut in (False,True):
   wd=d/str(mut);wd.mkdir();original=source.replace('y ^= @as(i64,17)','y |= @as(i64,17)') if mut else source;f=wd/'source.zig';f.write_text(original);refusal(b,'import-source',f,'--from','zig');report['prior_route_refusals']+=1;out=wd/'source.dur';out.write_bytes(typed(c,'import-source',f,'--from','zig'));assert typed(dur,'import-source',f,'--from','zig')==out.read_bytes();wire=wd/'source.durir';wire.write_bytes(typed(c,'ir',out));assert typed(c,'ir',wire)==wire.read_bytes();report['source_wire_roundtrip']+=1;want=[oracle(n,a,mut) for n,a in rows];spec=[tr.Case(n,a,v) for (n,a),v in zip(rows,want)]
   def check(k,v):assert len(v)==len(want) and all(type(a)==type(b) and a==b for a,b in zip(v,want)),(k,[(i,a,b) for i,(a,b) in enumerate(zip(v,want)) if a!=b][:6]);report[k]+=len(want)
   vv,orig=native(zig,cache,wd/'orig',original,rows,False);report['native_compiles']+=2
   for v in vv:check('native_original_zig',v)
   vv,gen=native(zig,cache,wd/'gen',typed(c,'convert',wire,'--to','zig').decode(),rows,True);report['native_compiles']+=2
   for v in vv:check('native_reexport_zig',v)
   for args in (('import-source',gen,'--from','zig'),('import',gen,'--from','zig','--ir',wire)):
    dst=wd/'no.dur';refusal(c,*args,'--out',dst);assert not dst.exists();report['negative_refusals']+=1
   v=[]
   for n,a in rows:
    j=json.loads(typed(c,'run',wire,'--function',n,*sum((['--arg',str(x).lower()] for x in a),[])));assert j['outcome']=='returned';x=j['value'];v.append(x['bool'] if 'bool' in x else int(x['int']))
   check('vm',v)
   for t in ('c','rust','go','python'):check('native_reexport_'+t,tr.native_results(c,wire,spec,t,p.cc,str(rustc),str(go)))
  H='pub fn probe(x: i64) i64 {%s}\npub fn main() i64 { return probe(@as(i64,42)); }';B='pub fn probe(x: i64) bool {%s}\npub fn main() i64 { return @as(i64,42); }'
  bad=[H%body for body in ('return x + @as(i64,1);','return @divTrunc(x,@as(i64,2));','return -x;','return x << @as(i64,1);','return x >> @as(i64,64);','return @as(i64,9223372036854775807) + @as(i64,1);','return @as(i64,9223372036854775808);','return @divTrunc(-@as(i64,9223372036854775807) - @as(i64,1),-@as(i64,1));','return @rem(-@as(i64,9223372036854775807) - @as(i64,1),-@as(i64,1));','return 1;','return @as(i64,01);','return @as(i64,0x1);','return @as(i64,x);','return x +% @as(i64,1);','return x +| @as(i64,1);','return x/@as(i64,2);','return x % @as(i64,2);','return +x;','return x.foo;','return x[0];','return call(x);','const y: i64 = x; y = @as(i64,1); return y;','var y: i64 = @as(i64,1); if (x==@as(i64,0)) {y = @as(i64,2);} else {y = @as(i64,3);} return y + @as(i64,1);','const y = x; return y;','while (true) {return x;}','if (x) {return x;} else {return @as(i64,1);}','return @intCast(x);','return x & true;','return x//hidden\n;','return x','const y: i64 = @as(i64,1); return x;','var y: i64 = x; return y;','return @as(i64,42);')]
  bad += [B%body for body in ('return !x;','return x === @as(i64,0);','return x !== @as(i64,0);','return x == true;','return x and true;','return x < true;','return true & false;','return ~true;','return x == @as(i64,1) == true;')]
  bad += [source.replace('a: i64','a: i32',1),source.replace('a: i64','a: anytype',1),source.replace('a: i64','a: ?i64',1),source.replace('a: i64','a',1),source.replace('a: i64','a: i64 = @as(i64,1)',1),source.replace('pub fn bits','fn bits',1),source.replace('pub fn bits','pub fn switch',1),source.replace('pub fn bits','pub fn test',1),source.replace('pub fn bits','pub fn i3',1),'pub fn main() { return @as(i64,42); }','const std=@import("std");\n'+source,'pub const S = struct { '+source+' };',source+'\nconst payload=@import("x.zig");',source.replace('return exact();','return /* hidden */exact();'),'pub fn main() i64 { const x:i64=@as(i64,1); return @as(i64,42); }']
  for i,s in enumerate(bad):
   f=d/f'bad{i}.zig';f.write_text(s);dst=d/'no.dur';rr=subprocess.run([c,'typed','import-source',f,'--from','zig','--out',dst],capture_output=True,timeout=120);assert rr.returncode and not dst.exists() and f.read_text()==s,(i,s,rr.stdout);report['negative_refusals']+=1
  # Actual Zig compiler errors: necessarily analyze source by invoking its module entry.
  for i,s in enumerate(('pub fn main() i64 { const x:i64=@as(i64,1); return @as(i64,42); }','pub fn main() i64 { var x:i64=@as(i64,1); return x; }','pub fn probe(a:i64,b:i64) i64{return a/b;} pub fn main() i64{return probe(@as(i64,4),@as(i64,2));}','pub fn probe(a:i64) i64{return @as(i64,42);} pub fn main() i64{return probe(@as(i64,1));}','pub fn main() i64 { if (@as(i64,1) == @as(i64,1) == true){return @as(i64,1);}else{return @as(i64,2);} }','pub fn i3() i64 {return @as(i64,1);} pub fn main() i64 {return @as(i64,42);}')):
   wd=d/f'syntax{i}';wd.mkdir();f=wd/'module.zig';f.write_text(s);driver=wd/'driver.zig';driver.write_text('const d=@import("module.zig"); pub fn main() void { _=d.main(); }');dst=d/'no.dur';refusal(c,'import-source',f,'--from','zig','--out',dst);assert not dst.exists();exe=wd/'bad';rr=subprocess.run([zig,'build-exe',driver,'-O','Debug','--cache-dir',wd/'cache','--global-cache-dir',cache,'-femit-bin='+str(exe)],capture_output=True,timeout=180);assert rr.returncode and not exe.exists() and b'error:' in rr.stderr,(rr.returncode,rr.stderr);report['negative_refusals']+=1;report['native_syntax_controls']+=1
  wd=d/'wrap';wd.mkdir();f=wd/'module.zig';f.write_text('pub fn wrap(x:i64) i64{return x +% @as(i64,1);}\npub fn main() i64{return wrap(@as(i64,9223372036854775807));}');refusal(c,'import-source',f,'--from','zig','--out',d/'no.dur');assert not (d/'no.dur').exists();driver=wd/'driver.zig';driver.write_text('const std=@import("std"); const d=@import("module.zig"); pub fn main() !void {try std.io.getStdOut().writer().print("{d}\\n", .{d.main()});}');exe=wd/'wrap';invoke(zig,'build-exe',driver,'-O','Debug','--cache-dir',wd/'cache','--global-cache-dir',cache,'-femit-bin='+str(exe));assert invoke(exe)==b'-9223372036854775808\n';report['native_wrap_controls']+=1;report['negative_refusals']+=1
  f=d/'wrong.txt';f.write_text(source);refusal(c,'import-source',f,'--from','zig','--out',d/'no.dur');assert not (d/'no.dur').exists();report['negative_refusals']+=1
 assert digest(zig)==report['zig_sha256'] and digest(c)==report['candidate_sha256'] and digest(b)==report['baseline_sha256'];report['mutant_changes_per_route']=sum(oracle(n,a,False)!=oracle(n,a,True) for n,a in rows);assert report['mutant_changes_per_route']>0;print(json.dumps(report,indent=2))
if __name__=='__main__':main()
