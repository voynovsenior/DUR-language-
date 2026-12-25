#!/usr/bin/env python3
"""Independent actual DPM dependency intent and activation authority qualification."""
import argparse,collections,hashlib,json,os,shutil,stat,subprocess,tempfile
from pathlib import Path
def digest_bytes(data):return hashlib.sha256(data).hexdigest()
def digest(f):return digest_bytes(f.read_bytes())
def canonical(lock,rows):return ('DURDEPS 1\nproject-lock '+lock+'\n'+''.join('package '+' '.join(row)+'\n'for row in sorted(rows))).encode('ascii')
def snapshot(root):
 out={}
 for f in [root,*sorted(root.rglob('*'))]:
  s=f.lstat();kind='link'if stat.S_ISLNK(s.st_mode)else 'file'if stat.S_ISREG(s.st_mode)else 'dir'if stat.S_ISDIR(s.st_mode)else 'other'
  out[str(f.relative_to(root))]=(kind,s.st_mode,s.st_mtime_ns,os.readlink(f)if kind=='link'else digest(f)if kind=='file'else None)
 return out
def qualify(exe,dur,ref,activate=False,require_overlap_refusal=False,reference_supports_edit=False):
 pins=[digest(f)for f in(exe,dur,ref)];counts=collections.Counter()
 with tempfile.TemporaryDirectory()as td:
  root=Path(td);reg=root/'registry';reg.mkdir();sizes={}
  def call(b,*args,reject=False):
   p=subprocess.run([b,'typed',*map(str,args)],cwd=root,capture_output=True,timeout=60)
   if reject:assert p.returncode and not p.stdout and p.stderr,(args,p.returncode,p.stdout,p.stderr)
   else:assert not p.returncode and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
   return p.stderr if reject else p.stdout
  def make(folder,name,ver,fmt=2,body='int main(){return 42;}'):
   folder.mkdir();(folder/'dur.project').write_text(f'DURPROJECT {fmt}\nname {name}\nversion {ver}\nprofile typed\nentry main.dur\n'+('module util.dur\n'if fmt==3 else ''))
   (folder/'main.dur').write_text(body if fmt==2 else 'int main(){return util(20);}')
   if fmt==3:(folder/'util.dur').write_text('int util(int x){return x+22;}')
   call(ref,'project','lock',folder);call(ref,'project','build',folder)
   return digest(folder/'dur.lock')
  def package(folder,name,ver,body,fmt=2):
   p=root/folder;pin=make(p,name,ver,fmt,body);call(ref,'project','pack',p,'--lock-sha256',pin,'--budget','100');pkg=p/'project.durpkg';hp=digest(pkg);call(ref,'registry','publish',reg,pkg,'--sha256',hp,'--budget','100')
   assert (reg/(hp+'.durpkg')).read_bytes()==pkg.read_bytes();sizes[hp]=pkg.stat().st_size;counts['actual_pinned_registry_publish']+=1
   return name,ver,hp
  old=package('pkga','aa-lib','1.2.3','int main(){return 42;}');updated=package('pkgb','aa-lib','2.3.4','int main(){return 43;}');equiv=package('pkgc','aa-lib','1.2.3','int main(){return 44;}');last=package('pkgd','zz-lib','0.9.8','int main(){return 45;}');new=package('pkge','mm-lib','3.2.1','int main(){return 46;}')
  reg_before=snapshot(reg);known={x[2]for x in(old,updated,equiv,last,new)}
  def inventory(b):
   raw=call(b,'registry','inventory',reg,'--budget','100')
   expected=[]
   for p in sorted(known):
    expected.append(call(ref,'registry','verify',reg,'--sha256',p,'--budget','100').rstrip().replace(b'"action":"verified"',b'"action":"self-consistent-local-object"'))
   prefix=b'{"profile":"genesis-typed-registry-inventory-v1","scope":"local self-consistency only; no trusted external pins","signature_verified":false,"executed":false,"entry_count":5,"total_bytes":'+str(sum(sizes.values())).encode()+b',"entries":['
   assert raw==prefix+b','.join(expected)+b']}\n';assert snapshot(reg)==reg_before;counts['canonical_sorted_registry_exact']+=1
  for b in (exe,dur):inventory(b)
  for fmt in (2,3):
   project=root/f'app{fmt}';lock=make(project,'app', '1.0.0',fmt);active=project/'dur.deps';staged=project/'dur.deps.next';active.write_bytes(canonical(lock,[old,last]));oldpin=digest(active);oldbytes=active.read_bytes();oldir=(project/'project.durir').read_bytes()
   def common(lp=lock,dp=oldpin,registry=reg,budget='100'):
    return ('--lock-sha256',lp,'--deps-sha256',dp,'--registry',registry,'--budget',budget)
   def audit(b,p=project,dp=oldpin):return call(b,'project','audit',p,*common(dp=dp))
   before=snapshot(project);prioraudit=audit(ref)
   for b in (exe,dur):assert audit(b)==prioraudit and snapshot(project)==before;counts['prior_active_audit_exact']+=1
   def edit(b,action,flags,**kw):return call(b,'project',action,project,*common(**kw),*flags)
   def edit_refuse(flags,only=None,**kw):
    before=snapshot(root)
    for b in (exe,dur):
     for mode in ([only]if only else ['deps-edit-plan','deps-edit-lock']):
      call(b,'project',mode,project,*common(**kw),*flags,reject=True);assert snapshot(root)==before;counts['edit_no_write_refusal']+=1
   def activation_args(out,proposed,**kw):
    a=common(**kw);return (*a[:4],'--proposed-sha256',proposed,*a[4:],'--into',out)
   def activation_refuse(out,proposed,**kw):
    before=snapshot(root)
    for b in (exe,dur):call(b,'project','deps-activate',project,*activation_args(out,proposed,**kw),reject=True);assert snapshot(root)==before;counts['activate_no_write_refusal']+=1
   scenarios=[('add',('--add',*new),[old,last,new]),('remove',('--remove',*last),[old]),('update',('--update',*old,updated[1],updated[2]),[updated,last])]
   for action,flags,rows in scenarios:
    expected=canonical(lock,rows);before=snapshot(root)
    if not activate:
     if reference_supports_edit:assert edit(ref,'deps-edit-plan',flags)==expected;counts['prior_edit_plan_exact']+=1
     else:call(ref,'project','deps-edit-plan',project,*common(),*flags,reject=True);counts['prior_edit_refused']+=1
     assert snapshot(root)==before
     for b in (exe,dur):
      assert edit(b,'deps-edit-plan',flags)==expected and snapshot(root)==before;counts['canonical_read_only_plan']+=1
      stage=edit(b,'deps-edit-lock',flags);r=json.loads(stage)
      assert r==dict(profile='genesis-typed-dependency-edit-v1',project='app',version='1.0.0',action=action,project_lock_sha256=lock,previous_deps_sha256=oldpin,proposed_deps_sha256=digest_bytes(expected),dependency_count=len(rows),total_package_bytes=sum(sizes[x[2]]for x in rows),budget_per_package=100,file='dur.deps.next',active_dependencies_changed=False,linked=False,resolved_transitively=False,signature_verified=False,executed=False,wrote_files=True),r
      assert staged.read_bytes()==expected and active.read_bytes()==oldbytes and snapshot(reg)==reg_before
      after=snapshot(root);created=str(staged.relative_to(root));parent=str(project.relative_to(root));assert set(after)-set(before)=={created} and all(after[k]==before[k]for k in before if k!=parent);counts['exact_staged_only_publication']+=1
      edit_refuse(flags,only='deps-edit-lock')
      # Prior audit of independent reviewed clone; no active dependency replacement.
      review=root/'review';shutil.copytree(project,review);(review/'dur.deps').write_bytes(expected);(review/'dur.deps.next').unlink();prior=call(ref,'project','audit',review,*common(dp=digest_bytes(expected)));review_before=snapshot(review)
      assert call(b,'project','audit',review,*common(dp=digest_bytes(expected)))==prior and snapshot(review)==review_before;counts['prior_reviewed_audit_exact']+=1
      shutil.rmtree(review);staged.unlink();before=snapshot(root)
    else:
     call(ref,'project','deps-edit-lock',project,*common(),*flags);assert staged.read_bytes()==expected;ppin=digest(staged)
     # Corrupt stale artifact intentionally: activation must regenerate from admitted source.
     (project/'project.durir').write_bytes(b'untrusted stale artifact');extra=project/'untrusted.txt';extra.write_bytes(b'not copied')
     before=snapshot(root);prior=call(ref,'project','audit',project,*common())
     for index,b in enumerate((exe,dur)):
      out=root/f'new{fmt}-{action}-{index}';raw=call(b,'project','deps-activate',project,*activation_args(out,ppin));j=json.loads(raw);after=snapshot(root)
      assert j['profile']=='genesis-typed-dependency-activation-v1'and j['action']==action and j['project_lock_sha256']==lock and j['previous_deps_sha256']==oldpin and j['active_deps_sha256']==ppin and j['ir_sha256']==digest_bytes(oldir)
      assert j['new_project'] and j['artifact_regenerated'] and not any(j[k]for k in ('original_project_changed','linked','resolved_transitively','signature_verified','executed'))
      assert set(p.name for p in out.iterdir())=={'dur.project','dur.lock','project.durir','dur.deps','main.dur'}|({'util.dur'}if fmt==3 else set())
      assert (out/'project.durir').read_bytes()==oldir and (out/'dur.deps').read_bytes()==expected and all((out/n).read_bytes()==(project/n).read_bytes()for n in ('dur.project','dur.lock','main.dur',*(['util.dur']if fmt==3 else [])))
      assert all(after[k]==before[k]for k in before if k!='.') and snapshot(reg)==reg_before;counts['new_project_only_exact_bytes']+=1
      aargs=('project','audit',out,*common(dp=ppin));vargs=('project','verify',out,'--lock-sha256',lock,'--budget','100');checkbefore=snapshot(out);assert call(b,*aargs)==call(ref,*aargs)and call(b,*vargs)==call(ref,*vargs)and snapshot(out)==checkbefore;counts['new_project_prior_audit_verify_exact']+=1
      activation_refuse(out,ppin);shutil.rmtree(out);before=snapshot(root)
     staged.unlink();extra.unlink();(project/'project.durir').write_bytes(oldir)
   if not activate:
    valid=('--add',*new)
    for flags in [('unknown',),('--add',*old),('--remove',*new),('--remove',old[0],old[1],last[2]),('--update',*old,equiv[1],equiv[2]),('--add',new[0],new[1],new[2].upper()),('--add',new[0],new[1],'0'*64),(*valid,'--remove',*old),(*valid,'--out',root/'forbidden')]:edit_refuse(flags)
    for kw in [dict(lp='0'*64),dict(dp='0'*64),dict(dp=oldpin.upper()),dict(registry=root/'missing'),dict(budget='1'),dict(budget='01')]:edit_refuse(valid,**kw)
    for bad in [oldbytes.replace(b'\n',b'\r\n'),canonical(lock,[old,last])+b' ',canonical('0'*64,[old,last]),canonical(lock,[old,old]),oldbytes.splitlines(keepends=True)[0]+oldbytes.splitlines(keepends=True)[1]+b''.join(reversed(oldbytes.splitlines(keepends=True)[2:]))]:
     active.write_bytes(bad);edit_refuse(valid,dp=digest(active));active.write_bytes(oldbytes)
    # Repinning malformed active bytes must not substitute for canonicality.
    for bad in [b'occupied',b'same-size-old']:
     staged.write_bytes(bad);edit_refuse(valid,only='deps-edit-lock');staged.unlink()
    staged.mkdir();edit_refuse(valid,only='deps-edit-lock');staged.rmdir()
    outside=root/'outside';outside.write_bytes(b'keep');staged.symlink_to(outside);edit_refuse(valid,only='deps-edit-lock');assert outside.read_bytes()==b'keep';staged.unlink()
    os.link(active,staged);edit_refuse(valid,only='deps-edit-lock');staged.unlink();assert active.read_bytes()==oldbytes
    source=project/'main.dur';saved=source.read_bytes();source.write_bytes(saved.replace(b'42',b'43')if fmt==2 else saved.replace(b'20',b'21'));edit_refuse(valid);source.write_bytes(saved)
    pf=reg/(old[2]+'.durpkg');saved=pf.read_bytes();pf.write_bytes(saved[:-1]+bytes([saved[-1]^1]));edit_refuse(('--remove',*old));pf.write_bytes(saved)
    pf.unlink();edit_refuse(('--remove',*old));pf.write_bytes(saved);reg_before=snapshot(reg)
    alias=root/'registry-link';alias.symlink_to(reg,target_is_directory=True);edit_refuse(valid,registry=alias);alias.unlink()
   else:
    valid=canonical(lock,[old,last,new]);staged.write_bytes(valid);ppin=digest(staged);out=root/'new-destination'
    for kw in [dict(lp='0'*64),dict(dp='0'*64),dict(budget='1'),dict(registry=root/'missing')]:activation_refuse(out,ppin,**kw)
    activation_refuse(out,'0'*64);activation_refuse(out,ppin.upper());activation_refuse(project/'child',ppin);activation_refuse(reg/'child',ppin);activation_refuse(root/'missing-parent'/'child',ppin)
    alias=root/'alias-registry';alias.symlink_to(reg,target_is_directory=True);alias_child=reg/'ordinary-subdir';alias_child.mkdir();activation_refuse(alias/'ordinary-subdir'/'child',ppin);alias_child.rmdir();alias.unlink();reg_before=snapshot(reg)
    out.write_bytes(b'keep');activation_refuse(out,ppin);out.unlink();out.mkdir();activation_refuse(out,ppin);out.rmdir();out.symlink_to(project,target_is_directory=True);activation_refuse(out,ppin);out.unlink()
    for bad in [oldbytes,canonical(lock,[updated,new]),canonical(lock,[equiv,last]),valid+b' ',valid.replace(b'\n',b'\r\n')]:
     staged.write_bytes(bad);activation_refuse(out,digest(staged))
    staged.write_bytes(valid);staged.unlink();activation_refuse(out,ppin);staged.write_bytes(valid)
    real=root/'candidate-copy';real.write_bytes(valid);staged.unlink();staged.symlink_to(real);activation_refuse(out,ppin);staged.unlink();staged.write_bytes(valid)
    source=project/'main.dur';saved=source.read_bytes();source.write_bytes(saved+b' ');activation_refuse(out,ppin);source.write_bytes(saved);staged.unlink()
   assert active.read_bytes()==oldbytes and snapshot(reg)==reg_before;counts['active_registry_unchanged']+=1
  # Registry/project root overlap is dangerous for staged publication; require
  # explicit fixed profile for this historical regression.
  if require_overlap_refusal and not activate:
   for same in (True,False):
    outer=root/('overlap-same'if same else 'overlap-nested');outer.mkdir()
    project=outer if same else outer/'project'
    if same:
     # make() creates directory, so remove empty root before constructing project.
     outer.rmdir()
    lp=make(project,'overlap','1.0.0')
    for f in reg.iterdir():shutil.copy2(f,outer/f.name)
    dp=project/'dur.deps';dp.write_bytes(canonical(lp,[old]));dpin=digest(dp);before=snapshot(outer)
    # Actual prior audit can admit explicit dependencies in the otherwise mixed directory.
    call(ref,'project','audit',project,'--lock-sha256',lp,'--deps-sha256',dpin,'--registry',outer,'--budget','100')
    for b in (exe,dur):
     args=('--lock-sha256',lp,'--deps-sha256',dpin,'--registry',outer,'--budget','100','--add',*new)
     assert call(b,'project','deps-edit-plan',project,*args)==canonical(lp,[old,new]) and snapshot(outer)==before;counts['overlap_read_only_plan_exact']+=1
     call(b,'project','deps-edit-lock',project,*args,reject=True);assert snapshot(outer)==before;counts['canonical_root_overlap_no_write_refusal']+=1
    if not same:
     alias=root/'overlap-alias';alias.symlink_to(outer,target_is_directory=True)
     before=snapshot(outer)
     for b in (exe,dur):call(b,'project','deps-edit-lock',alias/'project','--lock-sha256',lp,'--deps-sha256',dpin,'--registry',outer,'--budget','100','--add',*new,reject=True);assert snapshot(outer)==before;counts['canonical_alias_ancestry_no_write_refusal']+=1
     alias.unlink()
   # Registry nested under project is safe because staged output is a sibling, not inside registry.
   parent=root/'nested-registry-project';lp=make(parent,'nested-registry','1.0.0');nested=parent/'local-registry';nested.mkdir()
   for f in reg.iterdir():shutil.copy2(f,nested/f.name)
   dep=parent/'dur.deps';dep.write_bytes(canonical(lp,[old]));dpin=digest(dep);before=snapshot(nested)
   for b in (exe,dur):
    args=('--lock-sha256',lp,'--deps-sha256',dpin,'--registry',nested,'--budget','100','--add',*new)
    call(b,'project','deps-edit-lock',parent,*args);assert (parent/'dur.deps.next').read_bytes()==canonical(lp,[old,new]) and dep.read_bytes()==canonical(lp,[old]) and snapshot(nested)==before;counts['nested_registry_safe_sibling_publication']+=1
    (parent/'dur.deps.next').unlink()
  assert not any(p.name.startswith('.dur-pending-')for p in root.rglob('*'))
 assert [digest(f)for f in(exe,dur,ref)]==pins
 return dict(candidate_sha256=pins[0],dur_sha256=pins[1],reference_sha256=pins[2],profile='dependency-activation'if activate else 'dependency-intent-edit',counts=dict(counts),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--activate',action='store_true');p.add_argument('--require-overlap-refusal',action='store_true');p.add_argument('--reference-supports-edit',action='store_true');u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.activate,u.require_overlap_refusal,u.reference_supports_edit),indent=2)+'\n')
