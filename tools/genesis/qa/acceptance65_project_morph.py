#!/usr/bin/env python3
"""Independent actual multi-unit C/Rust project Morph acceptance, finite tests."""
import argparse,hashlib,itertools,json,os,pathlib,random,shutil,subprocess,tempfile,sys
P=pathlib.Path
sys.path.insert(0,str(P(__file__).resolve().parents[1]))
import trinity_ir8 as tr
tr.BOOL_FNS={'same'}
MIN,MAX=-(1<<63),(1<<63)-1

def digest(x):return hashlib.sha256(x if isinstance(x,bytes) else x.read_bytes()).hexdigest()
def invoke(*args,**kw):return subprocess.check_output(args,timeout=180,**kw)
def typed(c,*args):return invoke(c,'typed',*args)
def refusal(c,*args):
 r=subprocess.run([c,'typed',*args],capture_output=True,timeout=120);assert r.returncode and not r.stdout and r.stderr,(args,r.returncode,r.stdout,r.stderr)
def snapshot(d):return {p.name:p.read_bytes() for p in d.iterdir() if p.is_file()}
def make_fixture(root,kind,mut=False):
 root.mkdir(); header='DURPROJECT '+('2' if kind=='single' else '3')+'\nname project-morph\nversion 1.2.3\nprofile typed\nentry main.dur\n'
 if kind=='mixed':
  files={'main.dur':'int main(){return sum(20,22);} int test_add(){return sum(20,22)-42;}','lib.dur':'int sum(int a,int b){return a+b;}','ops.dur':f'int mix(bool b,int seed){{mut int x=seed;for(int i in -1..2){{x^=i;}}if(b){{x^={15 if mut else 13};}}else{{x&=-9;}}for(int j in 1..4){{x^=j;}}return x;}} int divop(int a,int b){{return a/b;}} bool same(int a,int b){{return a==b;}}'}
  declared={'main.dur':{'main','test_add'},'lib.dur':{'sum'},'ops.dur':{'mix','divop','same'}}
 elif kind=='generic':
  files={'main.dur':'int main(){return identity::<int>(42);} int test_id(){return identity::<int>(42)-42;}','lib.dur':'T identity<T>(T a){return a;}','ops.dur':'int probe(bool f,int a,int b){if(identity::<bool>(f)){return identity::<int>(a)+b;}else{return a^b;}}'}
  declared={'main.dur':{'main','test_id'},'lib.dur':set(),'ops.dur':{'probe'}}
 else:
  files={'main.dur':'int main(){return scale(21);} int scale(int x){return x*2;} bool same(int a,int b){return a==b;}'};declared={'main.dur':{'main','scale','same'}}
 for n,s in files.items():(root/n).write_text(s+'\n')
 if kind!='single':header+=''.join('module '+n+'\n' for n in sorted(files) if n!='main.dur')
 (root/'dur.project').write_text(header);(root/'unlisted.dur').write_text('deliberately invalid unlisted source');return declared

def oracle(kind,n,a,mut):
 if n=='main':return 42
 if n.startswith('test_'):return 0
 if n=='same':return a[0]==a[1]
 if n=='mix':
  f,x=a
  for i in range(-1,2):x^=i
  x=x^(15 if mut else 13) if f else x&-9
  for j in range(1,4):x^=j
  return x
 if n=='sum':v=a[0]+a[1]
 elif n=='scale':v=a[0]*2
 elif n=='probe':f,x,y=a;v=x+y if f else x^y
 elif n=='divop':
  x,y=a
  if y==0:return 'division_by_zero'
  if x==MIN and y==-1:return 'overflow'
  q=abs(x)//abs(y);return -q if (x<0)!=(y<0) else q
 else:raise AssertionError(n)
 return v if MIN<=v<=MAX else 'overflow'

def vectors(kind,mut):
 rng=random.Random(65081);edge=[MIN,MIN+1,-65,-1,0,1,2,63,64,MAX];pairs=list(itertools.product(edge,repeat=2))+[(rng.randint(MIN,MAX),rng.randint(MIN,MAX)) for _ in range(10)]
 if kind=='mixed':rows=[(n,a) for n in ('sum','divop','same') for a in pairs]+[('mix',(f,x)) for f in (False,True) for x in edge]+[('main',()),('test_add',())]
 elif kind=='generic':rows=[('probe',(f,x,y)) for f in (False,True) for x,y in pairs]+[('main',()),('test_id',())]
 else:rows=[('scale',(x,)) for x in edge]+[('same',a) for a in pairs]+[('main',())]
 return [tr.Case(n,a,oracle(kind,n,a,mut)) for n,a in rows]

def native_driver(root,lang,rows,cc,rustc,opt):
 # Only replace the generated standalone root entry with trusted case dispatch;
 # all split module source/function bodies remain intact.
 entry=root/('dur_entry.c' if lang=='c' else 'main.rs');drv=root/('driver.c' if lang=='c' else 'driver.rs');driver=tr.append_harness(entry.read_text(),lang,rows)
 for name in {r.name for r in rows}:
  encoded=''.join(ch if ch.isascii() and ch.isalnum() else '_'+format(ord(ch),'02x') for ch in name)
  if encoded!=name:driver=driver.replace('dur_fn_'+name+'(', 'dur_fn_'+encoded+'(')
 drv.write_text(driver);exe=root/('driver'+opt)
 if lang=='c':invoke(cc,'-std=c11',opt,'-Wall','-Wextra','-Werror','-fsanitize=undefined','-fno-sanitize-recover=all',drv,*sorted(root.glob('unit_*.c')),'-o',exe)
 else:invoke(rustc,'--edition=2021','-D','warnings','-C','overflow-checks=yes','-C','opt-level='+('0' if opt=='-O0' else '2'),drv,'-o',exe)
 result=[]
 for i,case in enumerate(rows):
  o=subprocess.run([exe,str(i)],capture_output=True,timeout=10)
  if o.returncode==1 and o.stderr==b'DUR: arithmetic trap\n' and not o.stdout:result.append('arithmetic_trap');continue
  assert o.returncode==0 and not o.stderr,(lang,i,o.returncode,o.stderr);v=o.stdout.decode().strip();result.append(v=='true' if case.name=='same' else int(v))
 return result

def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','rustc','cargo'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument('--cc',default='cc');ap.add_argument('--make',default='make');ap.add_argument('--allow-python-project',action='store_true');p=ap.parse_args();c,b,rustc,cargo=(x.resolve() for x in (p.candidate,p.baseline,p.rustc,p.cargo))
 report={'candidate_sha256':digest(c),'baseline_sha256':digest(b),'native_c_observations':0,'native_rust_observations':0,'vm_observations':0,'native_driver_builds':0,'real_make_builds':0,'real_cargo_builds':0,'standalone_successes':0,'standalone_traps':0,'negative_refusals':0,'prior_project_refusals':0,'deterministic_exports':0,'source_inventory_checks':0,'output_digest_checks':0,'generated_unit_checks':0,'prior_ir_exact':0,'prior_export_exact':0,'target_mutation_detected':0,'native_target_mutation_observations':0,'intended_source_mutations_per_route':0,'unexpected':0,'proof':False,'native_trap_contract':'generic arithmetic trap exit1 stderr; VM checks exact category'}
 ex=P(__file__).resolve().parents[3]/'examples/genesis'
 for f in sorted(ex.glob('typed*.dur')):
  old=subprocess.run([b,'typed','ir',f],capture_output=True,timeout=120)
  if old.returncode:continue
  assert typed(c,'ir',f)==old.stdout,f;report['prior_ir_exact']+=1
  for lang in ('c','rust','python','go','javascript','cpp','typescript','java','wat','zig','kotlin','csharp','swift'):
   assert typed(c,'convert',f,'--to',lang)==typed(b,'convert',f,'--to',lang),(f,lang);report['prior_export_exact']+=1
 with tempfile.TemporaryDirectory() as td:
  d=P(td)
  for kind,mut in [('mixed',False),('mixed',True),('generic',False),('single',False)]:
   wd=d/(kind+str(mut));wd.mkdir();root=wd/'original';declared=make_fixture(root,kind,mut);typed(b,'project','lock',root);typed(b,'project','build',root);pin=digest(root/'dur.lock');before=snapshot(root);rows=vectors(kind,mut);expected=[r.result for r in rows];native_want=['arithmetic_trap' if type(v) is str else v for v in expected]
   if mut:report['intended_source_mutations_per_route']=sum(r.result!=x.result for r,x in zip(rows,vectors(kind,False)))
   for lang in ('c','rust'):
    out=wd/lang;args=('project','convert',root,'--to',lang,'--lock-sha256',pin,'--into',out);refusal(b,*args);assert not out.exists();report['prior_project_refusals']+=1
    raw=typed(c,*args);j=json.loads(raw);assert raw==(out/'morph.json').read_bytes() and j['locked'] and j['built_ir_verified'] and not j['executed'] and not j['proof']
    assert j['ir_sha256']==digest(root/'project.durir') and j['lock_sha256']==pin and j['manifest_sha256']==digest(root/'dur.project')
    assert (out/'source.durir').read_bytes()==before['project.durir'] and (out/'source.dur.lock').read_bytes()==before['dur.lock'] and (out/'source.dur.project').read_bytes()==before['dur.project']
    assert set(x['file'] for x in j['sources'])==set(declared) and all(x['sha256']==digest(root/x['file']) for x in j['sources']);report['source_inventory_checks']+=len(j['sources'])
    offset=0
    for i,rec in enumerate(j['sources']):
     if i:offset+=1
     assert rec['virtual_start']==offset;offset+=(root/rec['file']).stat().st_size;assert rec['virtual_end']==offset
    assert set(x['file'] for x in j['outputs'])|{'morph.json'}==set(snapshot(out));assert all(x['sha256']==digest(out/x['file']) and x['bytes']==(out/x['file']).stat().st_size for x in j['outputs']);report['output_digest_checks']+=len(j['outputs'])
    actual={x['source']:set(x['functions']) for x in j['units']};assert all(actual[n]==v for n,v in declared.items()),actual; all_names=[n for u in j['units'] for n in u['functions']];assert len(all_names)==len(set(all_names));wire_functions={row.split()[1] for row in before['project.durir'].decode().splitlines() if row.startswith('fn ')};assert set(all_names)==wire_functions,(all_names,wire_functions);assert {x['function']:x['terminal_span'] for x in j['ir_functions']}=={row.split()[1]:[int(row.split()[2]),int(row.split()[3])] for row in before['project.durir'].decode().splitlines() if row.startswith('fn ')}
    if kind in ('mixed','generic'):assert actual[None] and all(n.startswith('genesis_') or '__genesis_' in n for n in actual[None]);report['generated_unit_checks']+=1
    repeat=wd/(lang+'-repeat');assert typed(c,'project','convert',root,'--to',lang,'--lock-sha256',pin,'--into',repeat)==raw;assert snapshot(out)==snapshot(repeat);report['deterministic_exports']+=1;assert snapshot(root)==before
    # The actual exported project build system is exercised before any harness changes.
    if lang=='c':invoke(p.make,'-C',out,'CC='+p.cc,'CFLAGS=-std=c11 -O2 -Wall -Wextra -Werror');exe=out/'dur-program';report['real_make_builds']+=1
    else:
     env=os.environ.copy();env['RUSTC']=str(rustc);env['RUSTFLAGS']='-D warnings';target=wd/'cargo-target';invoke(cargo,'build','--offline','--release','--manifest-path',out/'Cargo.toml','--target-dir',target,env=env);exe=target/'release/dur-program';report['real_cargo_builds']+=1
    assert invoke(exe)==b'42\n';report['standalone_successes']+=1
    for opt in ('-O0','-O2'):
     actual_v=native_driver(out,lang,rows,p.cc,str(rustc),opt);assert actual_v==native_want,(kind,lang,opt);report['native_'+lang+'_observations']+=len(rows);report['native_driver_builds']+=1
    if kind=='mixed' and not mut:
     # Independent edit of one target module should be observable and invalidate provenance.
     unit=next(x for x in j['units'] if x['source']=='lib.dur')['output'];f=repeat/unit;s=f.read_text();new=s.replace('dur_add(', 'dur_sub(',1) if lang=='c' else s.replace('checked_add(', 'checked_sub(',1);assert new!=s;f.write_text(new);assert digest(f)!=next(x['sha256'] for x in j['outputs'] if x['file']==unit);report['target_mutation_detected']+=1
     if lang=='c':invoke(p.make,'-C',repeat,'CC='+p.cc);exe=repeat/'dur-program'
     else:exe=repeat/'mutant';invoke(rustc,'--edition=2021',repeat/'main.rs','-o',exe)
     assert invoke(exe)==b'-2\n';report['native_target_mutation_observations']+=1
   for row in rows:
    j=json.loads(typed(c,'run',root/'project.durir','--function',row.name,*sum((['--arg',str(v).lower()] for v in row.args),[])));v=j['trap']['kind'] if j['outcome']=='trapped' else (j['value']['bool'] if 'bool' in j['value'] else int(j['value']['int']));assert type(v)==type(row.result) and v==row.result,(kind,row,v);report['vm_observations']+=1
   # Existing destination, bad pins and changed input must never create output or alter originals.
   absent=wd/'absent';existing=wd/'exists';existing.mkdir();(existing/'keep').write_text('sentinel');existing_snapshot=snapshot(existing)
   def reject(*args,dest=absent):refusal(c,'project','convert',root,*args,'--into',dest);assert (snapshot(dest)==existing_snapshot) if dest==existing else not dest.exists();report['negative_refusals']+=1
   reject('--to','c','--lock-sha256','0'*64);reject('--to','c','--lock-sha256','ABC');reject('--to','javascript' if p.allow_python_project else 'python','--lock-sha256',pin);reject('--to','rust','--lock-sha256',pin,dest=existing)
   for name in ('dur.project','main.dur','dur.lock','project.durir'):
    f=root/name;f.write_bytes(before[name]+b'\n');reject('--to','c','--lock-sha256',pin);f.write_bytes(before[name]);assert snapshot(root)==before
   for name in ('dur.lock','project.durir'):
    f=root/name;f.unlink();reject('--to','rust','--lock-sha256',pin);f.write_bytes(before[name]);assert snapshot(root)==before
   if hasattr(os,'symlink') and os.name!='nt':
    for name in ('dur.project','main.dur','dur.lock','project.durir'):
     f=root/name;copy=wd/('saved-'+name);copy.write_bytes(before[name]);f.unlink();f.symlink_to(copy);reject('--to','c','--lock-sha256',pin);f.unlink();f.write_bytes(before[name])
    link=wd/'linked-root';link.symlink_to(root,target_is_directory=True);refusal(c,'project','convert',link,'--to','c','--lock-sha256',pin,'--into',absent);assert not absent.exists();report['negative_refusals']+=1
    destlink=wd/'destlink';destlink.symlink_to(existing,target_is_directory=True);refusal(c,'project','convert',root,'--to','c','--lock-sha256',pin,'--into',destlink);assert snapshot(existing)==existing_snapshot;report['negative_refusals']+=1
   assert snapshot(root)==before
  # Actual standalone trap contract from both untouched generated target projects.
  root=d/'trap-project';root.mkdir();(root/'dur.project').write_text('DURPROJECT 2\nname trap-project\nversion 0.1.0\nprofile typed\nentry main.dur\n');(root/'main.dur').write_text('int main(){return 1/0;}');typed(b,'project','lock',root);typed(b,'project','build',root);pin=digest(root/'dur.lock')
  for lang in ('c','rust'):
   out=d/('trap-'+lang);typed(c,'project','convert',root,'--to',lang,'--lock-sha256',pin,'--into',out);exe=out/'trap';
   if lang=='c':invoke(p.cc,'-std=c11',out/'dur_entry.c',*out.glob('unit_*.c'),'-o',exe)
   else:invoke(rustc,'--edition=2021',out/'main.rs','-o',exe)
   r=subprocess.run([exe],capture_output=True);assert r.returncode==1 and not r.stdout and r.stderr==b'DUR: arithmetic trap\n';report['standalone_traps']+=1
 assert report['intended_source_mutations_per_route']>0 and digest(c)==report['candidate_sha256'] and digest(b)==report['baseline_sha256'];print(json.dumps(report,indent=2))
if __name__=='__main__':main()
