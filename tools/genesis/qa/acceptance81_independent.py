"""Own ordinary local project and registry tests; finite observations, not proof."""
import argparse,collections,hashlib,itertools,json,subprocess,tempfile
from pathlib import Path
H=lambda b:hashlib.sha256(b).hexdigest()
def run(exe,*a):return subprocess.run([exe,'typed',*map(str,a)],capture_output=True,timeout=60)
def ok(exe,*a):
 p=run(exe,*a);assert p.returncode==0 and not p.stderr,(a,p.stderr);return p.stdout
def snap(root):return {str(p.relative_to(root)):(p.stat().st_mode,p.stat().st_mtime_ns,H(p.read_bytes()) if p.is_file()else None)for p in (root,*root.rglob('*'))}
def main(p):
 c,ref=p.candidate.resolve(),p.reference.resolve(); d=p.dur.resolve();py=p.python.resolve();counts=collections.Counter()
 with tempfile.TemporaryDirectory() as td:
  w=Path(td)
  if p.mode in ('python','both'):
   root=w/'source';root.mkdir()
   files={'durmain.py':'from durunitmath import sumtwo\nfrom durunitpred import above\n\ndef choose(a: int, b: int) -> int:\n    if above(a, b):\n        return sumtwo(a, b)\n    else:\n        return sumtwo(b, b)\n\ndef main() -> int:\n    return choose(22, 20)\n','durunitmath.py':'def sumtwo(a: int, b: int) -> int:\n    return a ^ b\n','durunitpred.py':'def above(a: int, b: int) -> bool:\n    return a > b\n'}
   def manifest():
    for k,v in files.items():(root/k).write_text(v)
    lines=['PYTHONSOURCEPROJECT 1','name independent','version 1.0.0','modules independent']+[f'{"entry"if x=="durmain.py"else "module"} {x} {H((root/x).read_bytes())}'for x in files]
    f=root/'python.import';f.write_text('\n'.join(lines)+'\n');return H(f.read_bytes())
   pin=manifest();before=snap(root);args=('project','import-source',root,'--from','python','--manifest-sha256',pin,'--into');assert run(ref,*args,w/'old').returncode and not (w/'old').exists()
   vectors=list(itertools.product(range(-7,8),repeat=2));native=subprocess.check_output([py,'-B','-c','import durmain,json;print(json.dumps([durmain.choose(a,b) for a,b in '+repr(vectors)+']))'],cwd=root)
   vals=json.loads(native); first=None
   for num,exe in enumerate((c,d)):
    dest=w/f'import{num}';j=json.loads(ok(exe,*args,dest));assert j['source_only'] and not j['executed'] and not j['proof'] and j['source_manifest_sha256']==pin and len(j['source_units'])==3;assert snap(root)==before
    assert H((dest/'project.durir').read_bytes())==j['dur_ir_sha256']
    for row in j['source_units']:assert H((root/row['source']).read_bytes())==row['source_sha256'] and H((dest/row['output']).read_bytes())==row['output_sha256']
    state={f.name:f.read_bytes()for f in dest.iterdir()};assert first is None or state==first;first=state;counts['exact_import']+=1
    for (a,b),native in zip(vectors,vals):
     value=json.loads(ok(exe,'run',dest/'project.durir','--function','choose','--arg',a,'--arg',b))
     assert value['outcome']=='returned' and value['value']=={'int':str(native)} and native==(a^b if a>b else 0);counts['native_vm_numeric']+=1
    assert snap(root)==before
    for args2 in [args,('project','import-source',root,'--from','python','--manifest-sha256','0'*64,'--into')]:
     pre=snap(w);result=run(exe,*args2,dest);assert result.returncode and snap(w)==pre;counts['ordinary_refusal']+=1
   old=files['durmain.py'];files['durmain.py']=old.replace('from durunitpred import above\n','');badpin=manifest();pre=snap(w);bad=w/'bad';assert run(c,'project','import-source',root,'--from','python','--manifest-sha256',badpin,'--into',bad).returncode and not bad.exists() and snap(w)==pre;counts['missing_import_refusal']+=1
  if p.mode in ('registry','both'):
   reg=w/'registry';reg.mkdir();meta=w/'metadata';pairs=[]
   for n in (1,2):
    root=w/f'pkg{n}';root.mkdir();(root/'dur.project').write_text(f'DURPROJECT 2\nname sample{n}\nversion 1.2.3\nprofile typed\nentry main.dur\n');(root/'main.dur').write_text(f'int main(){{return {n};}}')
    ok(ref,'project','lock',root);ok(ref,'project','build',root);ok(ref,'project','pack',root,'--lock-sha256',H((root/'dur.lock').read_bytes()),'--budget','500');pack=root/'project.durpkg';pin=H(pack.read_bytes())
    ok(ref,'registry','publish',reg,pack,'--sha256',pin,'--budget','500');expected=ok(ref,'package','metadata',pack,'--sha256',pin,'--budget','500');pairs.append((pin,expected))
   for pin,want in pairs:
    meta.write_bytes(want);base=snap(w)
    for exe in (c,d):
     for budget in ('500','1000'):
      assert ok(exe,'registry','metadata',reg,'--sha256',pin,'--budget',budget)==want;counts['registry_metadata_exact']+=1
      rec=json.loads(ok(exe,'registry','verify-metadata',reg,'--sha256',pin,'--metadata',meta,'--metadata-sha256',H(want),'--budget',budget));assert rec['canonical_metadata_verified'] and not any(rec[k] for k in ['linked','executed','wrote_files','signature_verified']);counts['registry_verify']+=1;assert snap(w)==base
     for bad in [('registry','metadata',reg,'--sha256','0'*64,'--budget','500'),('registry','verify-metadata',reg,'--sha256',pin,'--metadata',meta,'--metadata-sha256','0'*64,'--budget','500')]:
      assert run(exe,*bad).returncode and snap(w)==base;counts['registry_no_write_refusal']+=1
 p.report.write_text(json.dumps({'candidate':H(c.read_bytes()),'dur':H(d.read_bytes()),'reference':H(ref.read_bytes()),'counts':counts,'unexpected':0,'proof':False},indent=2)+'\n')
if __name__=='__main__':
 a=argparse.ArgumentParser()
 for n in ('candidate','dur','reference','python','report'):a.add_argument('--'+n,type=Path,required=True)
 a.add_argument('--mode',choices=['python','registry','both'],default='both');main(a.parse_args())
