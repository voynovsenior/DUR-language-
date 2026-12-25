#!/usr/bin/env python3
"""Actual offline native Go project Trinity gate; finite tests, not proof."""
import argparse,json,os,pathlib,shutil,subprocess,tempfile
from acceptance65_project_morph import digest,invoke,typed,snapshot,make_fixture,oracle as prior_oracle
P=pathlib.Path
MIN,MAX=-(1<<63),(1<<63)-1

def oracle(kind,name,args,mut):
 if name=='shift_left':
  a,b=args
  if not 0<=b<=63:return 'invalid_shift'
  v=a<<b;return v if MIN<=v<=MAX else 'overflow'
 if name=='shift_right':
  a,b=args;return a>>b if 0<=b<=63 else 'invalid_shift'
 if name=='negate':
  a,=args;return 'overflow' if a==MIN else -a
 if name=='unused':return 'overflow' if args[0]==MAX else 42
 return prior_oracle(kind,name,args,mut)
def rows(kind):
 if kind=='mixed':return [('main',()),('test_add',()),('sum',(20,22)),('sum',(MIN,-1)),('sum',(MAX,1)),('sum',(MIN,0)),('divop',(1,0)),('divop',(MIN,-1)),('divop',(-7,3)),('divop',(7,-3)),('same',(7,7)),('same',(7,-7)),('mix',(True,MIN)),('mix',(False,MIN)),('mix',(True,MAX)),('mix',(False,-1)),('mix',(True,0)),('shift_left',(1,63)),('shift_left',(-1,63)),('shift_left',(1,64)),('shift_left',(1,-1)),('shift_right',(MIN,63)),('shift_right',(1,64)),('negate',(MIN,)),('negate',(42,)),('unused',(MAX,)),('unused',(1,))]
 if kind=='generic':return [('main',()),('test_id',()),('probe',(True,20,22)),('probe',(True,MAX,1)),('probe',(False,MIN,1)),('probe',(False,MAX,-1))]
 return [('main',()),('scale',(21,)),('scale',(MIN,)),('scale',(MAX,)),('same',(MIN,MIN)),('same',(MIN,MAX))]
def vectors(path,rs):path.write_text('DURVECTORS 1\n'+''.join(n+(' '+' '.join(str(v).lower() for v in aa) if aa else '')+'\n' for n,aa in rs))
def call(exe,root,lang,pin,target,vec,compiler,compiler_pin):
 r=subprocess.run([exe,'typed','project','trinity',root,'--to',lang,'--lock-sha256',pin,'--target-dir',target,'--vectors',vec,'--compiler',compiler,'--compiler-sha256',compiler_pin],capture_output=True,timeout=180);assert r.stdout and not r.stderr,(r.returncode,r.stdout,r.stderr);j=json.loads(r.stdout);assert r.returncode=={'MATCHED_TESTS':0,'FAILED':1,'UNSUPPORTED':2}[j['status']],(r.returncode,j);assert j['profile']=='genesis-trinity-native-project-v1' and not j['proof'] and not j['compiler_snapshot'];return r.returncode,j

def synth(cc,d,name,body):
 src=d/(name+'.c');out=d/name;src.write_text(body);invoke(cc,'-std=c11','-O2','-Wall','-Wextra','-Werror',src,'-o',out);assert out.read_bytes()[:4]==b'\x7fELF';return out

def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','dur-cli','go'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument('--cc',default='cc');p=ap.parse_args();c,b,dur,go=(x.resolve() for x in (p.candidate,p.baseline,p.dur_cli,p.go));cc=P(shutil.which(p.cc)).resolve();pins={'go':digest(go)};compilers={'go':go};assert pins['go']=='309fc42328fbde1e2e57f9f464c0114f7c2a87cd9096c054ea7fb258894168c9';os.environ.update(GOENV='/invalid-go-env',GOWORK='/invalid-go-work',GOFLAGS='-invalid-go-flag',GOTOOLCHAIN='bad-toolchain',GOPROXY='https://invalid.invalid',GOCACHE='/invalid-cache')
 report={'candidate_sha256':digest(c),'baseline_sha256':digest(b),'dur_cli_sha256':digest(dur),'compiler_pins':pins,'matched_cli_runs':0,'native_go_observations':0,'vm_observations':0,'coarse_arithmetic_trap_matches':0,'bool_matches':0,'i64_matches':0,'prior_command_refusals':0,'negative_preflight_refusals':0,'forged_metadata_refusals':0,'no_compiler_marker_preflight':0,'synthetic_wrong_native_detected':0,'synthetic_nonelf_artifact_refused':0,'synthetic_compiler_replacement_refused':0,'dur_cli_observations':0,'prior_ir_exact':0,'prior_export_exact':0,'source_mutation_changes_per_target':0,'unexpected':0,'proof':False}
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
   wd=d/(kind+str(mut));wd.mkdir();root=wd/'original';make_fixture(root,kind,mut)
   if kind=='mixed':
    f=root/'ops.dur';f.write_text(f.read_text()+'\nint shift_left(int a,int b){return a<<b;} int shift_right(int a,int b){return a>>b;} int negate(int a){return -a;} int unused(int a){int ignored=a+1;return 42;}\n')
   typed(b,'project','lock',root);typed(b,'project','build',root);pin=digest(root/'dur.lock');source=snapshot(root);vec=wd/'vectors.dvt';rs=rows(kind);vectors(vec,rs)
   if mut:report['source_mutation_changes_per_target']=sum(oracle(kind,n,a,False)!=oracle(kind,n,a,True) for n,a in rs)
   for lang in ('go',):
    target=wd/lang;typed(b,'project','convert',root,'--to',lang,'--lock-sha256',pin,'--into',target);original=snapshot(target);compiler=compilers[lang];compiler_pin=pins[lang]
    prior=subprocess.run([b,'typed','project','trinity',root,'--to',lang,'--lock-sha256',pin,'--target-dir',target,'--vectors',vec,'--compiler',compiler,'--compiler-sha256',compiler_pin],capture_output=True);assert prior.returncode and not prior.stdout;report['prior_command_refusals']+=1
    rc,j=call(c,root,lang,pin,target,vec,compiler,compiler_pin);assert rc==0,j;assert j['compiler_invoked'] and j['compiler_pin_rechecked'] and j['native_executed'] and j['reason'] is None
    assert j['lock_sha256']==pin and j['ir_sha256']==digest(root/'project.durir') and j['morph_manifest_sha256']==digest(target/'morph.json') and j['vectors_sha256']==digest(vec) and j['compiler_sha256']==compiler_pin and len(j['native_artifact_sha256'])==64
    assert j['vector_count']==len(rs)==j['matched']==len(j['observations']);assert 'coarse trap-class' in j['native_trap_contract']
    for i,((n,a),r) in enumerate(zip(rs,j['observations'])):
     v=oracle(kind,n,a,mut);vm=['trap',v] if type(v) is str else (['bool',v] if type(v) is bool else ['i64',str(v)]);native=['trap','arithmetic_trap'] if type(v) is str else vm
     assert r=={'index':i,'function':n,'args':[['bool',x] if type(x) is bool else ['i64',str(x)] for x in a],'vm':vm,'native':native,'matched':True},(r,vm,native)
     report['coarse_arithmetic_trap_matches' if type(v) is str else ('bool_matches' if type(v) is bool else 'i64_matches')]+=1
    report['matched_cli_runs']+=1;report['native_'+lang+'_observations']+=len(rs);report['vm_observations']+=len(rs);assert snapshot(root)==source and snapshot(target)==original
    if kind=='mixed' and not mut:
     rc,other=call(dur,root,lang,pin,target,vec,compiler,compiler_pin);assert rc==0 and other['observations']==j['observations'];report['dur_cli_observations']+=len(rs)
     def rejected(r=root,t=target,v=vec,comp=compiler,cp=compiler_pin,lp=pin):
      before=snapshot(t);before_source=snapshot(r);code,x=call(c,r,lang,lp,t,v,comp,cp);assert code==2 and not x['compiler_invoked'] and not x['native_executed'] and x['reason'],x;assert snapshot(t)==before and snapshot(r)==before_source;report['negative_preflight_refusals']+=1;return x
     rejected(lp='0'*64);rejected(cp='0'*64);rejected(comp=P('relative-compiler'));rejected(comp=wd/'missing-compiler')
     for bad in ['DURVECTORS 1\nmain -0\n','DURVECTORS 1\nmain +1\n','DURVECTORS 1\nmain  1\n','DURVECTORS 1\nmain true\n','DURVECTORS 1\nsum true 1\n','DURVECTORS 1\nsum 1\n','DURVECTORS 1\nunknown\n','DURVECTORS 1\nmain','DURVECTORS 1\n','DURVECTORS 1\n'+'main\n'*65,'DURVECTORS 1\nsum 9223372036854775808 1\n']:
      badfile=wd/'bad.vectors';badfile.write_text(bad);rejected(v=badfile)
     f=target/next(n for n in original if n.startswith('unit_'));old=f.read_bytes();new=old+b'\n';f.write_bytes(new);rejected();meta=target/'morph.json';j0=json.loads(original['morph.json']);
     for x in j0['outputs']:
      if x['file']==f.name:x['sha256']=digest(new);x['bytes']=len(new)
     meta.write_text(json.dumps(j0,separators=(',',':'))+'\n');rejected();report['forged_metadata_refusals']+=1;f.write_bytes(old);meta.write_bytes(original['morph.json'])
     extra=target/'unexpected';extra.write_text('not original');rejected();extra.unlink();assert snapshot(target)==original
     if os.name!='nt':
      sy=wd/(lang+'-vectors-link');sy.symlink_to(vec);rejected(v=sy)
     script=wd/'not-elf.sh';script.write_text('#!/bin/sh\nexit 0\n');script.chmod(0o700);rejected(comp=script,cp=digest(script))
     if lang=='go':
      marker=wd/'native-compiler-marker';marker_code='#include <stdio.h>\nint main(void){FILE*f=fopen('+json.dumps(str(marker))+',"w");if(f){fputs("invoked",f);fclose(f);}return 0;}';marker_compiler=synth(cc,wd,'marker-compiler',marker_code)
      badfile=wd/'bad-marker';badfile.write_text('DURVECTORS 1\nsum true 1\n');rejected(v=badfile,comp=marker_compiler,cp=digest(marker_compiler));assert not marker.exists();report['no_compiler_marker_preflight']+=1
      f.write_bytes(new);rejected(comp=marker_compiler,cp=digest(marker_compiler));f.write_bytes(old);assert not marker.exists();report['no_compiler_marker_preflight']+=1
      one=wd/'one.vectors';vectors(one,[('main',())]);wrong=synth(cc,wd,'wrong-native','#include <stdio.h>\nint main(void){puts("i64 999");return 0;}')
      fake_code='#include <stdio.h>\n#include <sys/stat.h>\nint main(void){FILE*in=fopen('+json.dumps(str(wrong))+',"rb");FILE*out=fopen("native-project","wb");if(!in||!out)return 1;int ch;while((ch=fgetc(in))!=EOF){if(fputc(ch,out)==EOF)return 2;}fclose(in);if(fclose(out))return 3;return chmod("native-project",0700)!=0;}'
      fake=synth(cc,wd,'wrong-compiler',fake_code);rc,x=call(c,root,lang,pin,target,one,fake,digest(fake));assert rc==1 and x['status']=='FAILED' and x['compiler_invoked'] and x['compiler_pin_rechecked'] and x['native_executed'] and x['native_artifact_sha256']==digest(wrong) and x['matched']==0 and x['observations'][0]['native']==['i64','999'],x;report['synthetic_wrong_native_detected']+=1
      bad_artifact=synth(cc,wd,'bad-artifact-compiler','#include <stdio.h>\n#include <sys/stat.h>\nint main(void){FILE*f=fopen("native-project","w");if(!f)return 1;fputs("#!/bin/sh\\necho fake\\n",f);fclose(f);return chmod("native-project",0700)!=0;}');rc,x=call(c,root,lang,pin,target,one,bad_artifact,digest(bad_artifact));assert rc==2 and x['compiler_invoked'] and x['compiler_pin_rechecked'] and not x['native_executed'] and x['native_artifact_sha256'] is None,x;report['synthetic_nonelf_artifact_refused']+=1
      replacement=wd/'replacement-compiler';shutil.copyfile(wrong,replacement);replacement.chmod(0o700);fake_path=wd/'self-changing-compiler';change_code=fake_code.replace('return chmod("native-project",0700)!=0;', 'if(chmod("native-project",0700))return 4;return rename('+json.dumps(str(replacement))+','+json.dumps(str(fake_path))+')!=0;');changing=synth(cc,wd,'self-changing-compiler',change_code);old_pin=digest(changing);rc,x=call(c,root,lang,pin,target,one,changing,old_pin);assert rc==2 and x['compiler_invoked'] and not x['compiler_pin_rechecked'] and not x['native_executed'] and digest(changing)!=old_pin,x;report['synthetic_compiler_replacement_refused']+=1
   assert snapshot(root)==source
 assert report['source_mutation_changes_per_target']>0 and digest(c)==report['candidate_sha256'] and digest(b)==report['baseline_sha256'];print(json.dumps(report,indent=2))
if __name__=='__main__':main()
