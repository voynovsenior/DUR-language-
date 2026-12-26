#!/usr/bin/env python3
"""Run the Russian tutorial exactly, including its negative example.
Optional native adapters are built from the matching DUR-written sources.
"""
import argparse,json,os,struct,subprocess,tempfile
from pathlib import Path
def main():
 p=argparse.ArgumentParser()
 p.add_argument('genesis',type=Path)
 p.add_argument('--examples',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/tutorial')
 p.add_argument('--cib9-emit',type=Path);p.add_argument('--cib9-run',type=Path)
 p.add_argument('--ciba-emit',type=Path);p.add_argument('--ciba-run',type=Path)
 p.add_argument('--native',action='store_true',help='Compile exported C and Rust using cc/rustc')
 a=p.parse_args();compiler=a.genesis.resolve();examples=a.examples.resolve()
 counts=dict(checks=0,source_results=0,ir_results=0,recovered_results=0,edge_results=0,negative=0,native_exports=0,selfhost_results=0)
 def call(*args,ok=True):
  r=subprocess.run([compiler,'typed',*map(str,args)],capture_output=True,timeout=30)
  assert (r.returncode==0)==ok,(args,r.stdout,r.stderr)
  return r.stdout if ok else r.stderr
 def result(*args):
  return json.loads(call('run',*args))
 def expect(r,n):assert r['outcome']=='returned' and r['value']=={'int':str(n)},r
 with tempfile.TemporaryDirectory() as td:
  d=Path(td)
  names=[*sorted(examples.glob('0*.dur')),examples/'10_scalar_match.dur',examples/'14_result.dur']
  assert len(names)==11,names
  for f in names:
   call('check',f);counts['checks']+=1
   expect(result(f),42);counts['source_results']+=1
   ir=d/f'{f.stem}.durir';call('ir',f,'--out',ir);expect(result(ir),42);counts['ir_results']+=1
   recovered=d/f'{f.stem}-recovered.dur';call('recover',ir,'--out',recovered);expect(result(recovered),42);counts['recovered_results']+=1
  for f,fn,args,n in [('01_scalars.dur','add',(20,22),42),('06_array_lookup.dur','lookup',(-1,),-1),('06_array_lookup.dur','lookup',(3,),-1),('07_option.dur','select',(False,42),0),('09_guarded_range.dur','total',(8,),-1),('10_scalar_match.dur','classify',(-2,),7)]:
   flags=['--function',fn]
   for v in args:flags+=['--arg',str(v).lower()]
   expect(result(examples/f,*flags),n);counts['edge_results']+=1
  r=result(examples/'05_branch_loans.dur','--function','choose','--arg',20,'--arg','false')
  assert r['outcome']=='trapped' and r['trap']['kind']=='division_by_zero',r;counts['edge_results']+=1
  r=result(examples/'01_scalars.dur','--function','add','--arg',9223372036854775807,'--arg',1)
  assert r['outcome']=='trapped' and r['trap']['kind']=='overflow',r;counts['edge_results']+=1
  assert b'DUR-O002' in call('check',examples/'11_conflict_negative.dur',ok=False);counts['negative']+=1
  marker=d/'missing-marker.dur';marker.write_text((examples/'02_generics.dur').read_text().replace('impl Numeric for int {}',''));call('check',marker,ok=False);counts['negative']+=1
  corrected=d/'fixed-loan.dur'
  corrected.write_text((examples/'11_conflict_negative.dur').read_text().replace("""*parent = 42;
        return *child;""","""int saved = *child;
        *parent = 42;
        return saved;"""))
  expect(result(corrected),20);counts['edge_results']+=1
  if a.native:
   source=d/'04_scoped_loans.durir'
   for lang,cmd,suffix in [('c',['cc','-std=c11','-O2'],'c'),('rust',['rustc','--edition=2021','-O'],'rs')]:
    f=d/f'loans.{suffix}';call('convert',source,'--to',lang,'--out',f);exe=d/f'loans-{suffix}'
    subprocess.run(cmd+[str(f),'-o',str(exe)],check=True,capture_output=True,timeout=30)
    assert subprocess.check_output([exe],timeout=10).strip()==b'42';counts['native_exports']+=1
  for name,emit,run,fixture,values,expected in [('9',a.cib9_emit,a.cib9_run,'12_cib9_source.dur',(82,2),'RESULT I64 42'),('A',a.ciba_emit,a.ciba_run,'13_ciba_source.dur',(10,),'RESULT I64 45')]:
   if emit is None and run is None:continue
   assert emit is not None and run is not None
   env=dict(os.environ,DUR_STORAGE_ROOT=td)
   source=d/'source.dur';source.write_bytes((examples/fixture).read_bytes())
   report=subprocess.check_output([emit.resolve()],env=env,timeout=15).decode().splitlines()
   magic='CIB'+name;assert len(report)==2 and report[0].startswith(magic+' ') and report[1]=='0',report
   program=d/f'program.cib{name.lower()}';wire=bytes.fromhex(report[0].split()[1]);program.write_bytes(wire)
   args=d/f'args.cia{name.lower()}';args.write_bytes(('CIA'+name).encode()+bytes([len(values)])+b''.join(b'\x01'+struct.pack('<q',v) for v in values))
   assert subprocess.check_output([run.resolve()],env=env,timeout=15).decode().splitlines()==[expected,'0']
   assert program.read_bytes()==wire and source.read_bytes()==(examples/fixture).read_bytes()
   counts['selfhost_results']+=1
 print(json.dumps(counts,sort_keys=True))
if __name__=='__main__':main()
