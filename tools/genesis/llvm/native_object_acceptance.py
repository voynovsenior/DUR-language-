#!/usr/bin/env python3
"""Actual CLI object emission, independent ABI checks and refusals. No general proof."""
import argparse, hashlib, json, os, pathlib, platform, subprocess, tempfile, time

def sha(p):return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
def run(cmd, ok=True):
 p=subprocess.run([str(x) for x in cmd],capture_output=True,timeout=45)
 assert (p.returncode==0)==ok,(cmd,p.returncode,p.stderr)
 return p.stdout

def qualify(exe,other,llc,cc,native_target="x86_64-linux"):
 assert platform.system()=="Linux" and platform.machine()=={"x86_64-linux":"x86_64","arm64-linux":"aarch64"}[native_target],("native architecture mismatch",platform.machine(),native_target)
 pin=sha(llc); count=0; receipts=[]
 with tempfile.TemporaryDirectory(prefix='dur-object-qa-') as d:
  root=pathlib.Path(d);s=root/'kernel.dur';s.write_text('int sum(int a,int b){return a+b;} int main(){return sum(20,22);}\n')
  ir=root/'kernel.durir';ir.write_bytes(run([exe,'typed','ir',s]));before=(s.read_bytes(),ir.read_bytes())
  for target in ('x86_64-linux','arm64-linux','arm64-macos'):
   objects=[]
   for binary,source in ((exe,s),(other,ir)):
    out=root/(str(len(receipts))+'.o');args=[binary,'typed','object',source,'--target',target,'--llc',llc,'--llc-sha256',pin,'--out',out]
    r=json.loads(run(args));raw=out.read_bytes();assert r['target']==target and r['llc_sha256']==pin and r['object_sha256']==sha(out) and r['object_bytes']==len(raw) and r['executed'] is False and r['certified'] is False
    if target=='arm64-macos':assert raw[:4]==b'\xcf\xfa\xed\xfe' and int.from_bytes(raw[4:8],'little')==0x100000c and int.from_bytes(raw[12:16],'little')==1
    else:assert raw[:7]==b'\x7fELF\x02\x01\x01' and int.from_bytes(raw[16:18],'little')==1 and int.from_bytes(raw[18:20],'little')==(62 if target=='x86_64-linux' else 183)
    receipts.append(r);objects.append(raw);count+=1
    run(args,False);assert out.read_bytes()==raw;count+=1
    if target==native_target:
     harness=root/'host.c';harness.write_text('#include <stdint.h>\n#include <stdio.h>\nextern int32_t dur8_main(int64_t*);\nextern int32_t dur8_sum(int64_t,int64_t,int64_t*);\nint main(void){int64_t x=-1; if(dur8_main(&x)!=0 || x!=42)return 1; if(dur8_sum(3,4,&x)!=0 || x!=7)return 2; x=123; if(dur8_sum(INT64_MAX,1,&x)!=1 || x!=123)return 3;puts("42");return 0;}\n');native=root/'host';run([cc,harness,out,'-o',native]);assert run([native])==b'42\n';count+=3
   assert objects[0]==objects[1],target;count+=1
  # Fake tool script cannot run when pin mismatches; no destination on refusal.
  fake=root/'fake-llc';marker=root/'executed';fake.write_text('#!/bin/sh\n: > '+str(marker)+'\n');fake.chmod(0o700)
  for label,tool,checksum in [('wrong-pin',llc,'0'*64),('bad-pin',llc,'A'*64),('missing',root/'not-found',pin),('fake-pin-mismatch',fake,pin)]:
   dest=root/(label+'.o');run([exe,'typed','object',s,'--target','x86_64-linux','--llc',tool,'--llc-sha256',checksum,'--out',dest],False);assert not dest.exists() and not marker.exists();count+=1
  # A caller-trusted synthetic tool's descendant can retain stderr after its
  # direct parent exits. Do not block indefinitely waiting for EOF.
  if os.name=='posix' and pathlib.Path('/bin/sleep').is_file():
   linger=root/'linger-llc';linger.write_text('#!/bin/sh\n/bin/sleep 5 >&2 &\nexit 0\n');linger.chmod(0o700)
   dest=root/'lingering.o';t=time.monotonic();run([exe,'typed','object',s,'--target','x86_64-linux','--llc',linger,'--llc-sha256',sha(linger),'--out',dest],False);assert not dest.exists() and time.monotonic()-t<4;count+=1
  bad=root/'bad.dur';bad.write_text('int main(){return true;}');dest=root/'bad.o';run([exe,'typed','object',bad,'--target','x86_64-linux','--llc',llc,'--llc-sha256',pin,'--out',dest],False);assert not dest.exists();count+=1
  assert (s.read_bytes(),ir.read_bytes())==before;count+=1
 return {'compiler_sha256':sha(exe),'second_cli_sha256':sha(other),'llc_sha256':pin,'checks':count,'receipts':receipts,'native_target':native_target,'scope':f'Linux host native {native_target} ABI check; other target ELF/Mach-O emitted, header checked only; no general certificate'}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--genesis',type=pathlib.Path,required=True);p.add_argument('--dur',type=pathlib.Path,required=True);p.add_argument('--llc',type=pathlib.Path,required=True);p.add_argument('--cc',default='cc');p.add_argument('--report',type=pathlib.Path);p.add_argument('--native-target',choices=('x86_64-linux','arm64-linux'),default='x86_64-linux');a=p.parse_args();r=qualify(a.genesis.resolve(),a.dur.resolve(),a.llc.resolve(),a.cc,a.native_target);s=json.dumps(r,indent=2)+'\n';print(s,end='');a.report and a.report.write_text(s)
