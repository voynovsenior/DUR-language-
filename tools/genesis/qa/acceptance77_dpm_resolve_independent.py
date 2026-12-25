#!/usr/bin/env python3
"""Independent pinned DPM numeric resolver and complete catalog authority; no linking or proof."""
import argparse,collections,hashlib,itertools,json,os,shutil,stat,subprocess,tempfile
from pathlib import Path
def H(b):return hashlib.sha256(b).hexdigest()
def digest(f):return H(f.read_bytes())
def snapshot(root):
 out={}
 for f in [root,*sorted(root.rglob('*'))]:
  s=f.lstat();kind='link'if stat.S_ISLNK(s.st_mode)else 'file'if stat.S_ISREG(s.st_mode)else 'dir'if stat.S_ISDIR(s.st_mode)else 'other'
  out[str(f.relative_to(root))]=(kind,s.st_mode,s.st_mtime_ns,os.readlink(f)if kind=='link'else digest(f)if kind=='file'else None)
 return out
def version_key(t):return t[0],tuple(map(int,t[1].split('.'))),t[2]
def catalog(rows):return ('DURREGISTRY 1\n'+''.join('package '+' '.join(row)+'\n'for row in sorted(rows,key=version_key))).encode()
def deps(lock,rows):return ('DURDEPS 1\nproject-lock '+lock+'\n'+''.join('package '+' '.join(row)+'\n'for row in sorted(rows))).encode()
def qualify(exe,dur,ref,reference_supports_resolution=False):
 pins=[digest(f)for f in(exe,dur,ref)];counts=collections.Counter()
 with tempfile.TemporaryDirectory()as td:
  root=Path(td);reg=root/'registry';reg.mkdir();rows=[]
  def call(b,*args,reject=False):
   p=subprocess.run([b,'typed',*map(str,args)],cwd=root,capture_output=True,timeout=60)
   if reject:assert p.returncode and not p.stdout and p.stderr,(args,p.returncode,p.stdout,p.stderr)
   else:assert not p.returncode and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
   return p.stdout
  def make(folder,name,ver,body='int main(){return 42;}',fmt=2):
   folder.mkdir();(folder/'dur.project').write_text(f'DURPROJECT {fmt}\nname {name}\nversion {ver}\nprofile typed\nentry main.dur\n'+('module util.dur\n'if fmt==3 else ''))
   (folder/'main.dur').write_text(body if fmt==2 else 'int main(){return util(20);}')
   if fmt==3:(folder/'util.dur').write_text('int util(int x){return x+22;}')
   call(ref,'project','lock',folder);call(ref,'project','build',folder);return digest(folder/'dur.lock')
  def package(folder,name,ver,body,publish=True):
   p=root/folder;lp=make(p,name,ver,body);call(ref,'project','pack',p,'--lock-sha256',lp,'--budget','100');f=p/'project.durpkg';pin=digest(f)
   if publish:call(ref,'registry','publish',reg,f,'--sha256',pin,'--budget','100');assert (reg/(pin+'.durpkg')).read_bytes()==f.read_bytes();counts['actual_pinned_registry_publish']+=1
   return (name,ver,pin),f
  for i,v in enumerate(['0.0.0','1.2.9','1.2.10','1.10.0','2.0.0']):
   row,_=package('alpha'+str(i),'alpha',v,f'int main(){{return {i+1};}}');rows.append(row)
  for i,v in enumerate(['0.0.0','4294967295.4294967295.4294967295']):
   row,_=package('beta'+str(i),'beta',v,f'int main(){{return {i+20};}}');rows.append(row)
  row,_=package('gamma','gamma','9.0.0','int main(){return 33;}');rows.append(row)
  trusted=H(catalog(rows));before=snapshot(root)
  def cat(b,registry=reg,budget='100',reject=False):return call(b,'registry','catalog',registry,'--budget',budget,reject=reject)
  def catalog_exact():
   before=snapshot(root)
   for b in (exe,dur):assert cat(b)==catalog(rows) and snapshot(root)==before;counts['canonical_numeric_catalog_exact']+=1
   if reference_supports_resolution:assert cat(ref)==catalog(rows)and snapshot(root)==before;counts['prior_catalog_exact']+=1
  catalog_exact()
  empty=root/'empty';empty.mkdir();before=snapshot(root)
  for b in (exe,dur):assert cat(b,empty)==b'DURREGISTRY 1\n'and snapshot(root)==before;counts['empty_catalog_exact']+=1
  if not reference_supports_resolution:cat(ref,reject=True);assert snapshot(root)==before;counts['prior_catalog_refused']+=1
  find=lambda name,ver:next(row for row in rows if row[:2]==(name,ver))
  for fmt in (2,3):
   project=root/f'app{fmt}';lock=make(project,'app','0.1.0',fmt=fmt);active=project/'dur.deps';staged=project/'dur.deps.next'
   active.write_bytes(deps(lock,[find('alpha','1.2.9')]));staged.write_bytes(deps(lock,[find('gamma','9.0.0')]))
   def args(reqs,registry=reg,pin=trusted,lp=lock,budget='100'):
    return ('project','deps-resolve',project,'--lock-sha256',lp,'--registry',registry,'--catalog-sha256',pin,'--budget',budget,*[x for n,s in reqs for x in ('--require',n,s)])
   def resolve(reqs,wanted,**kw):
    before=snapshot(root);expected=deps(lock,wanted)
    if reference_supports_resolution:assert call(ref,*args(reqs,**kw))==expected and snapshot(root)==before;counts['prior_resolve_exact']+=1
    else:call(ref,*args(reqs,**kw),reject=True);assert snapshot(root)==before;counts['prior_resolve_refused']+=1
    for b in (exe,dur):
     assert call(b,*args(reqs,**kw))==expected and snapshot(root)==before;counts['numeric_resolve_exact_no_write']+=1
    # Confirm prior exact plan uses explicit selected package identities, not this implementation's output as oracle.
    if kw.get('registry',reg)==reg:
     flags=[x for n,v,p in wanted for x in ('--package',n,v,p)];assert call(ref,'project','deps-plan',project,'--lock-sha256',lock,'--registry',reg,'--budget','100',*flags)==expected;assert snapshot(root)==before;counts['prior_exact_plan_bytes']+=1
   for reqs,wanted in [
    ([('alpha','>=1.2.9,<1.3.0')],[find('alpha','1.2.10')]),
    ([('alpha','>=1.2.10,<2.0.0')],[find('alpha','1.10.0')]),
    ([('alpha','>=0.0.0,<2.0.0'),('beta','=4294967295.4294967295.4294967295')],[find('alpha','1.10.0'),find('beta','4294967295.4294967295.4294967295')]),
    ([('beta','=0.0.0'),('alpha','=1.2.9')],[find('beta','0.0.0'),find('alpha','1.2.9')]),
    ([('alpha','>=1.2.10,<1.10.0')],[find('alpha','1.2.10')]),
    ([('alpha','=2.0.0')],[find('alpha','2.0.0')]),([],[])]:
    resolve(reqs,wanted)
    if len(reqs)>1:resolve(list(reversed(reqs)),wanted)
   resolve([],[],registry=empty,pin=H(b'DURREGISTRY 1\n'))
   def refuse(reqs,flags=(),**kw):
    before=snapshot(root)
    for b in (exe,dur):call(b,*args(reqs,**kw),*flags,reject=True);assert snapshot(root)==before;counts['resolver_no_write_refusal']+=1
   valid=[('alpha','>=1.0.0,<2.0.0')]
   bad=[('alpha','1.2.9'),('alpha','^1.2.9'),('alpha','>=1.2.9'),('alpha','>=1.2.9, <2.0.0'),('alpha','>=2.0.0,<1.0.0'),('alpha','>=1.2.9,<1.2.9'),('alpha','=01.2.9'),('alpha','=1.2.9-rc'),('alpha','=1.2.9+build'),('alpha','=4294967296.0.0'),('alpha','=9.0.0'),('missing','=1.0.0'),('Alpha','=1.2.9')]
   for req in bad:refuse([req])
   refuse([('alpha','=1.2.9'),('alpha','=1.2.10')]);refuse(valid,flags=('--out',root/'forbidden'));refuse(valid,pin='0'*64);refuse(valid,pin=trusted.upper());refuse(valid,lp='0'*64);refuse(valid,budget='01');refuse(valid,budget='1')
   source=project/'main.dur';saved=source.read_bytes();source.write_bytes(saved+b' ');refuse(valid);source.write_bytes(saved)
   # A newly authentic, unrelated package changes the catalog pin. Prior old pin must fail.
   other,of=package(f'other{fmt}','unrelated',f'1.0.{fmt}','int main(){return 77;}',False)
   call(ref,'registry','publish',reg,of,'--sha256',other[2],'--budget','100');refuse(valid);(reg/(other[2]+'.durpkg')).unlink()
   # A conflicting *unrelated* package version must fail the entire catalog and resolver.
   conflict,cf=package(f'conflict{fmt}','gamma','9.0.0','int main(){return 99;}',False);call(ref,'registry','publish',reg,cf,'--sha256',conflict[2],'--budget','100')
   before=snapshot(root)
   for b in (exe,dur):cat(b,reject=True);assert snapshot(root)==before;counts['global_ambiguous_catalog_refusal']+=1
   refuse(valid,pin=H(catalog(rows+[conflict])));(reg/(conflict[2]+'.durpkg')).unlink()
   # Exact supplied catalog pin cannot authorize tampered package content or noncatalog members.
   gp=reg/(find('gamma','9.0.0')[2]+'.durpkg');saved=gp.read_bytes();gp.write_bytes(saved[:-1]+bytes([saved[-1]^1]));refuse(valid);gp.write_bytes(saved)
   gp.unlink();refuse(valid);gp.write_bytes(saved)
   extra=reg/'unlisted.txt';extra.write_text('untrusted');refuse(valid);extra.unlink()
   alias=root/f'alias{fmt}';alias.symlink_to(reg,target_is_directory=True);refuse(valid,registry=alias);alias.unlink()
   # Member symlink with identical bytes is still not authorized by canonical regular-file policy.
   backing=root/f'backing{fmt}';backing.write_bytes(saved);gp.unlink();gp.symlink_to(backing);refuse(valid);gp.unlink();gp.write_bytes(saved)
   assert active.read_bytes()==deps(lock,[find('alpha','1.2.9')]) and staged.read_bytes()==deps(lock,[find('gamma','9.0.0')]);counts['active_staged_unchanged']+=1
   catalog_exact()
 assert [digest(f)for f in(exe,dur,ref)]==pins
 return dict(candidate_sha256=pins[0],dur_sha256=pins[1],reference_sha256=pins[2],counts=dict(counts),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--reference-supports-resolution',action='store_true');u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.reference_supports_resolution),indent=2)+'\n')
