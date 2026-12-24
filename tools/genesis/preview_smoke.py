#!/usr/bin/env python3
"""Qualify a trusted extracted Genesis preview CLI on a native runner.

Requires Python 3, system C compiler and rustc. No LLVM installation, network,
Cargo checkout, third-party packages, shell commands or external input code.
"""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

DEFAULT_EXAMPLES = Path(__file__).resolve().parents[2] / 'examples' / 'genesis'
EXAMPLES = (
    ('morph_demo.dur', 1, 42),
    ('calls_demo.dur', 2, 49),
    ('branch_demo.dur', 3, 42),
    ('nested_demo.dur', 4, 4),
    ('divrem_demo.dur', 5, -32),
    ('bitwise_demo.dur', 6, 11),
    ('shift_demo.dur', 7, 22),
    ('logical_demo.dur', 5, 42),
    ('bool_demo.dur', 5, 42),
    ('generic_demo.dur', 2, 42),
)
MIN = -(1 << 63)
MAX = (1 << 63) - 1


def require(condition, label):
    if not condition:
        raise ValueError(label)


def cmd(argv, cwd):
    proc = subprocess.run([str(x) for x in argv], cwd=cwd,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=90, check=False)
    if proc.returncode:
        raise ValueError(f'{Path(str(argv[0])).name} exited {proc.returncode}: '
                         f'{proc.stderr.decode(errors="replace")[-1200:]}')
    return proc.stdout


def structural_ir(raw):
    """Exclude function source spans only, retaining the header and operations."""
    lines=[]
    for line in raw.decode('ascii').splitlines():
        if line.startswith('fn '):
            words=line.split()
            require(len(words)>=4 and all(s.isdigit() for s in words[2:4]),
                    'invalid function spans')
            line=' '.join(words[:2]+words[4:])
        lines.append(line)
    return lines


def qualify(binary, examples, cc, rustc):
    checks=[]
    binary_sha=hashlib.sha256(binary.read_bytes()).hexdigest()
    def record(label, passed=True):
        require(passed, label)
        checks.append(label)

    with tempfile.TemporaryDirectory(prefix='dur-preview-smoke-') as tmp:
        wd=Path(tmp)
        def dur(*args):
            return cmd([binary,*args],wd)
        def vm(src, func='main', args=(), fuel=None, trace=None):
            flags=['--function',func]
            for a in args:
                flags += ['--arg',str(a)]
            if fuel is not None:
                flags+=['--fuel',str(fuel)]
            if trace is not None:
                flags+=['--trace',str(trace)]
            obs=json.loads(dur('run',src,*flags))
            require(obs.get('profile')=='genesis-vm-v1','wrong VM profile')
            return obs
        def value(obs,want):
            return obs.get('outcome')=='returned' and obs.get('value')==str(want)
        def trapped(obs,kind):
            return obs.get('outcome')=='trapped' and obs.get('trap',{}).get('kind')==kind

        version=dur('--version').decode('ascii').strip()
        record('version',version=='DUR Genesis 3.0.0-dev (IR1/IR2/IR3/IR4/IR5/IR6/IR7 experimental)')
        tools={'cc':cmd([cc,'--version'],wd).decode(errors='replace').splitlines()[0],
               'rustc':cmd([rustc,'--version'],wd).decode(errors='replace').splitlines()[0],
               'python':sys.version.split()[0]}
        for fname,ir,want in EXAMPLES:
            src=wd/fname
            shutil.copyfile(examples/fname,src)
            canonical=wd/(src.stem+'.durir')
            raw=dur('ir',src)
            expected_header=f'DURIR {ir} i64-checked'
            record(f'IR{ir}:canonical_header',raw.splitlines()[0].decode('ascii')==expected_header)
            canonical.write_bytes(raw)
            for path,kind in [(src,'source'),(canonical,'wire')]:
                record(f'IR{ir}:check_{kind}',dur('check',path).decode().startswith('OK '+expected_header+' '))
                record(f'IR{ir}:vm_{kind}',value(vm(path),want))
            recovered=wd/(src.stem+'-recovered.dur')
            dur('recover',canonical,'--out',recovered)
            record(f'IR{ir}:recovery_structure',structural_ir(dur('ir',recovered))==structural_ir(raw))
            record(f'IR{ir}:recovered_value',value(vm(recovered),want))

        for fn,x,want in [('guard',0,21),('guard',2,21),('guard',3,0),
                          ('andguard',0,0),('andguard',2,21),('andguard',3,0)]:
            record(f'logical:{fn}:{x}',value(vm('logical_demo.durir',fn,(x,)),want))
        for x in (0,1,-1):
            record(f'bool literal short circuit:{x}',value(vm('bool_demo.durir','choose',(x,)),42))
        record('generic concrete instantiation',value(vm('generic_demo.durir','keep',(23,)),23))
        for fname,_,_ in EXAMPLES:
            go=dur('convert',wd/(Path(fname).stem+'.durir'),'--to','go')
            record(f'go export:{fname}',b'package main' in go and b'func ' in go)
        typed=wd/'typed_demo.dur';shutil.copyfile(examples/'typed_demo.dur',typed)
        typed_wire=wd/'typed_demo.durir';typed_wire.write_bytes(dur('typed','ir',typed))
        record('typed IR8 header',typed_wire.read_bytes().startswith(b'DURIR 8 i64-bool-checked\n'))
        record('typed main',json.loads(dur('typed','run',typed_wire))['value']=={'int':'42'})
        record('typed genuine Bool',json.loads(dur('typed','run',typed_wire,'--function','flip','--arg','false'))['value']=={'bool':True})
        record('typed lazy skipped trap',json.loads(dur('typed','run',typed_wire,'--function','guard','--arg','false','--arg','0'))['value']=={'bool':False})
        record('typed selected trap',json.loads(dur('typed','run',typed_wire,'--function','guard','--arg','true','--arg','0'))['trap']['kind']=='division_by_zero')
        restored=wd/'typed-restored.dur';dur('typed','recover',typed_wire,'--out',restored)
        record('typed recovery structure',structural_ir(dur('typed','ir',restored))==structural_ir(typed_wire.read_bytes()))
        record('typed Shield',json.loads(dur('typed','shield',typed_wire))['profile']=='genesis-typed-shield-v1')
        for lang,marker in [('c','int64_t'),('rust','fn '),('python','def '),('go','package main')]:
            record(f'typed export:{lang}',marker.encode() in dur('typed','convert',typed_wire,'--to',lang))
        for lang,suffix in [('c','c'),('rust','rs'),('python','py'),('go','go')]:
            target_file=wd/('typed-metadata.'+suffix)
            dur('typed','convert',typed_wire,'--to',lang,'--out',target_file)
            recovered=wd/('typed-metadata-'+lang+'.dur')
            dur('typed','import',target_file,'--from',lang,'--ir',typed_wire,'--out',recovered)
            record(f'typed metadata import:{lang}',structural_ir(dur('typed','ir',recovered))==structural_ir(typed_wire.read_bytes()))
        for lang,suffix in [('c','c'),('rust','rs'),('python','py'),('go','go')]:
            source=examples/'import'/('typed_bool.'+suffix)
            recovered=wd/('typed-source-'+lang+'.dur')
            dur('typed','import-source',source,'--from',lang,'--out',recovered)
            record(f'typed source import:{lang}',json.loads(dur('typed','run',recovered,'--function','flip','--arg','false'))['value']=={'bool':True} and json.loads(dur('typed','run',recovered))['value']=={'int':'0'})
        lazy=wd/'typed_lazy_demo.dur'
        shutil.copyfile(examples/'typed_lazy_demo.dur',lazy)
        lazy_wire=wd/'typed_lazy_demo.durir'
        lazy_wire.write_bytes(dur('typed','ir',lazy))
        record('typed lazy return main',json.loads(dur('typed','run',lazy_wire))['value']=={'int':'42'})
        record('typed lazy return skipped div',json.loads(dur('typed','run',lazy_wire,'--function','guard','--arg','false','--arg','0'))['value']=={'bool':False})
        record('typed lazy return reached div',json.loads(dur('typed','run',lazy_wire,'--function','guard','--arg','true','--arg','0'))['trap']['kind']=='division_by_zero')
        recovered=wd/'lazy-recovered.dur'
        dur('typed','recover',lazy_wire,'--out',recovered)
        record('typed lazy return recovery',structural_ir(dur('typed','ir',recovered))==structural_ir(lazy_wire.read_bytes()))
        generic=wd/'typed_generic_demo.dur'
        shutil.copyfile(examples/'typed_generic_demo.dur',generic)
        generic_wire=wd/'typed_generic_demo.durir'
        generic_wire.write_bytes(dur('typed','ir',generic))
        record('typed generic main',json.loads(dur('typed','run',generic_wire))['value']=={'int':'42'})
        record('typed generic Bool specialization',json.loads(dur('typed','run',generic_wire,'--function','select_value','--arg','false'))['value']=={'bool':False})
        multi=examples/'typed_multi_generic_demo.dur'
        record('typed multi generic main',json.loads(dur('typed','run',multi))['value']=={'int':'42'})
        record('typed multi generic Bool name',json.loads(dur('typed','run',multi,'--function','choose__genesis_bool','--arg','false','--arg','true','--arg','false'))['value']=={'bool':False})
        record('typed multi generic i64 name',json.loads(dur('typed','run',multi,'--function','choose__genesis_i64','--arg','true','--arg','-7','--arg','42'))['value']=={'int':'-7'})
        i64_recovered=wd/'typed-i64-source.dur'
        dur('typed','import-source',examples/'import'/'typed_i64.py','--from','python','--out',i64_recovered)
        record('typed Python i64 source',json.loads(dur('typed','run',i64_recovered))['value']=={'int':'42'})
        nested_generic=examples/'typed_nested_generic_demo.dur'
        record('typed nested generic main',json.loads(dur('typed','run',nested_generic))['value']=={'int':'42'})
        record('typed nested generic Bool',json.loads(dur('typed','run',nested_generic,'--function','wrap__genesis_bool','--arg','false'))['value']=={'bool':False})
        go_i64=wd/'typed-i64-go-source.dur'
        dur('typed','import-source',examples/'import'/'typed_i64.go','--from','go','--out',go_i64)
        record('typed Go i64 source',json.loads(dur('typed','run',go_i64))['value']=={'int':'42'})
        for lang,suffix in [('c','c'),('rust','rs')]:
            foreign_i64=wd/('typed-i64-'+lang+'-source.dur')
            dur('typed','import-source',examples/'import'/('typed_i64.'+suffix),'--from',lang,'--out',foreign_i64)
            record('typed '+lang+' i64 source',json.loads(dur('typed','run',foreign_i64))['value']=={'int':'42'})
        tuple_demo=examples/'typed_tuple_demo.dur'
        record('typed immutable tuple main',json.loads(dur('typed','run',tuple_demo))['value']=={'int':'42'})
        for lang,suffix in [('go','go'),('rust','rs')]:
            static_ops=wd/('typed-static-'+lang+'.dur')
            dur('typed','import-source',examples/'import'/('typed_static_ops.'+suffix),'--from',lang,'--out',static_ops)
            record('typed '+lang+' static shift',json.loads(dur('typed','run',static_ops))['value']=={'int':'42'})
        nested_tuple=examples/'typed_nested_tuple_demo.dur'
        record('typed nested immutable tuple',json.loads(dur('typed','run',nested_tuple))['value']=={'int':'42'})
        record('typed immutable record',json.loads(dur('typed','run',examples/'typed_record_demo.dur'))['value']=={'int':'42'})
        record('typed immutable array',json.loads(dur('typed','run',examples/'typed_array_demo.dur'))['value']=={'int':'42'})
        record('typed mutable linear scalar',json.loads(dur('typed','run',examples/'typed_mutation_demo.dur'))['value']=={'int':'42'})
        tuple_import=wd/'typed-python-tuple.dur'
        dur('typed','import-source',examples/'import'/'typed_tuple_local.py','--from','python','--out',tuple_import)
        record('typed Python immutable tuple source',json.loads(dur('typed','run',tuple_import))['value']=={'int':'42'})
        record('typed bounded conditional join',json.loads(dur('typed','run',examples/'typed_join_demo.dur'))['value']=={'int':'42'})
        record('typed bounded literal range',json.loads(dur('typed','run',examples/'typed_range_demo.dur'))['value']=={'int':'42'})
        rust_mutation=wd/'typed-rust-mutation.dur'
        dur('typed','import-source',examples/'import'/'typed_rust_mutation.rs','--from','rust','--out',rust_mutation)
        record('typed Rust linear mutation source',json.loads(dur('typed','run',rust_mutation))['value']=={'int':'42'})
        record('typed sequential scalar joins',json.loads(dur('typed','run',examples/'typed_sequential_join_demo.dur'))['value']=={'int':'42'})
        go_mutation=wd/'typed-go-mutation.dur'
        dur('typed','import-source',examples/'import'/'typed_go_mutation.go','--from','go','--out',go_mutation)
        record('typed Go linear mutation source',json.loads(dur('typed','run',go_mutation))['value']=={'int':'42'})
        record('typed local fieldless enum',json.loads(dur('typed','run',examples/'typed_enum_demo.dur'))['value']=={'int':'42'})
        rust_joins=wd/'typed-rust-joins.dur'
        dur('typed','import-source',examples/'import'/'typed_rust_joins.rs','--from','rust','--out',rust_joins)
        record('typed Rust conditional writes',json.loads(dur('typed','run',rust_joins))['value']=={'int':'84'})
        rust_array=wd/'typed-rust-array.dur'
        dur('typed','import-source',examples/'import'/'typed_rust_array.rs','--from','rust','--out',rust_array)
        record('typed Rust fixed array source',json.loads(dur('typed','run',rust_array))['value']=={'int':'42'})
        contract=wd/'chain-contract.durir'
        contract.write_bytes(dur('typed','ir',examples/'typed_chain_contract.dur'))
        cp=hashlib.sha256(contract.read_bytes()).hexdigest()
        initial=wd/'chain-initial';initial.mkdir();next_dir=wd/'chain-next';next_dir.mkdir()
        dur('chain','init',contract,'--contract-sha256',cp,'--value','10','--into',initial)
        old=initial/'state.dcs';sp=hashlib.sha256(old.read_bytes()).hexdigest()
        dur('chain','batch',old,'--state-sha256',sp,'--gas','100','--input','2','--input','-5','--input','35','--into',initial)
        batch=initial/'batch.dct';bp=hashlib.sha256(batch.read_bytes()).hexdigest()
        dur('chain','replay',contract,old,batch,'--contract-sha256',cp,'--state-sha256',sp,'--batch-sha256',bp,'--into',next_dir)
        state=next_dir/'state.dcs';verify=json.loads(dur('chain','verify',contract,old,batch,state,'--contract-sha256',cp,'--state-sha256',sp,'--batch-sha256',bp))
        record('typed local chain replay',len(state.read_bytes())==84 and int.from_bytes(state.read_bytes()[44:52],'little',signed=True)==42 and int.from_bytes(state.read_bytes()[36:44],'little')==3 and hashlib.sha256(old.read_bytes()).hexdigest()==sp)


        for lang,suffix in [('go','go'),('rust','rs'),('c','c'),('python','py')]:
            local_witness=wd/('typed-local-'+lang+'.dur')
            dur('typed','import-source',examples/'import'/('typed_local_witness.'+suffix),'--from',lang,'--out',local_witness)
            wire=dur('typed','ir',local_witness)
            record('typed '+lang+' local witness',json.loads(dur('typed','run',local_witness))['value']=={'int':'42'} and b'bind 0' in wire and b'local 0' in wire and b'shl' in wire)
        project=wd/'typed-smoke'
        dur('typed','new',project)
        starter=project/'main.dur'
        starter.write_bytes(starter.read_bytes()+b'\nint test_ready(){if(ready(true)){return 0;}else{return 1;}}\n')
        dur('typed','project','lock',project)
        record('typed project lock', (project/'dur.lock').read_bytes().startswith(b'DURLOCK 2\nprofile typed\n'))
        record('typed project check', b'DURIR 8 i64-bool-checked' in dur('typed','project','check',project))
        record('typed project run',json.loads(dur('typed','project','run',project))['value']=={'int':'42'})
        suite=json.loads(dur('typed','project','test',project))
        record('typed project test',suite['profile']=='genesis-typed-project-test-v1' and suite['passed']==1)
        dur('typed','project','build',project)
        record('typed project artifact',json.loads(dur('typed','run',project/'project.durir'))['value']=={'int':'42'})
        locked=(project/'dur.lock').read_bytes()
        pin=hashlib.sha256(locked).hexdigest()
        verified=json.loads(dur('typed','project','verify',project,'--lock-sha256',pin,'--budget','100'))
        executed=json.loads(dur('typed','project','run-verified',project,'--lock-sha256',pin,'--budget','100'))
        record('typed pinned project verify and run',verified['executed'] is False and verified['lock_sha256']==pin and verified['artifact_verified'] and executed['executed'] is True and executed['value']=={'int':'42'} and executed['fuel_used']<=verified['max_fuel'] and (project/'dur.lock').read_bytes()==locked)
        packed=json.loads(dur('typed','project','pack',project,'--lock-sha256',pin,'--budget','100'))
        pkg=project/'project.durpkg';pinhash=hashlib.sha256(pkg.read_bytes()).hexdigest()
        package_verified=json.loads(dur('typed','package','verify',pkg,'--sha256',pinhash,'--budget','100'))
        into=wd/'reviewed-ir';into.mkdir()
        imported_pkg=json.loads(dur('typed','package','import',pkg,'--sha256',pinhash,'--budget','100','--into',into))
        record('typed portable pinned package',all(x['executed'] is False for x in (packed,package_verified,imported_pkg)) and package_verified['package_sha256']==pinhash and (into/'project.durir').read_bytes()==(project/'project.durir').read_bytes() and json.loads(dur('typed','run',into/'project.durir'))['value']=={'int':'42'})


        dpm3=wd/'typed-multi-source-smoke';dpm3.mkdir()
        (dpm3/'dur.project').write_bytes(b'DURPROJECT 3\nname smoke\nversion 0.1.0\nprofile typed\nentry main.dur\nmodule lib.dur\n')
        (dpm3/'main.dur').write_bytes(b'int main(){return answer();}')
        (dpm3/'lib.dur').write_bytes(b'int answer(){return 42;} int test_lib(){return answer()-42;}')
        dur('typed','project','lock',dpm3)
        record('typed project v3 exact lock',(dpm3/'dur.lock').read_bytes().startswith(b'DURLOCK 3\nprofile typed\n') and b'source lib.dur ' in (dpm3/'dur.lock').read_bytes())
        dur('typed','project','check',dpm3);dur('typed','project','build',dpm3)
        record('typed project v3 cross-file run',json.loads(dur('typed','project','run',dpm3))['value']=={'int':'42'} and json.loads(dur('typed','run',dpm3/'project.durir'))['value']=={'int':'42'})
        record('typed project v3 cross-file suite',json.loads(dur('typed','project','test',dpm3))['passed']==1)
        inventory=json.loads(dur('typed','project','inventory',dpm3))
        record('typed project v3 exact inventory',inventory['lock_verified'] and inventory['manifest_format']==3 and [s['file'] for s in inventory['sources']]==['main.dur','lib.dur'])
        nested='nested_demo.durir'
        for x,want in [(-11,1),(-1,2),(11,3),(0,4)]:
            record(f'nested:{x}',value(vm(nested,'classify',(x,)),want))
        divrem='divrem_demo.durir'
        for x,y,q,r in [(-17,5,-3,-2),(17,-5,-3,2),(-17,-5,3,-2),(MIN,1,MIN,0)]:
            record(f'quotient:{x}/{y}',value(vm(divrem,'quotient',(x,y)),q))
            record(f'remainder:{x}%{y}',value(vm(divrem,'remainder',(x,y)),r))
        for name in ['quotient','remainder']:
            zero=vm(divrem,name,(1,0))
            overflow=vm(divrem,name,(MIN,-1))
            for obs,kind in [(zero,'division_by_zero'),(overflow,'overflow')]:
                record(f'{name}:{kind}',trapped(obs,kind) and obs['trap']['function']==name)
        full=vm(divrem,'quotient',(-17,5),fuel=3,trace=32)
        record('fuel_and_trace',value(full,-3) and full['fuel_used']==3 and
               [e['op'] for e in full['trace']]==['Arg(0)','Arg(0)','Arg(1)','Arg(1)','Div','Div'] and
               full['trace_truncated'] is False)
        record('deterministic_trace',full==vm(divrem,'quotient',(-17,5),fuel=3,trace=32))
        short=vm(divrem,'quotient',(-17,5),fuel=2,trace=32)
        record('fuel_exhausted',trapped(short,'fuel_exhausted') and short['fuel_used']==2)
        capped=vm(divrem,'quotient',(-17,5),fuel=3,trace=2)
        record('trace_prefix',value(capped,-3) and capped['trace_truncated'] is True and
               capped['trace']==full['trace'][:2])

        fixture=wd/'generated-lazy.dur'
        fixture.write_text('int test(int x) { if (x != 0) { return 73; } else { return 1 / x; } }\n'
                           'int main() { return test(1); }\n',encoding='ascii')
        record('generated_lazy',value(vm(fixture),73) and
               trapped(vm(fixture,'test',(0,)),'division_by_zero'))
        ordering=wd/'generated-order.dur'
        ordering.write_text('int before(int x) { return (1 / 0) + (x + 1); }\n'
                            'int after(int x) { return (x + 1) + (1 / 0); }\n'
                            'int main() { return 0; }\n',encoding='ascii')
        record('first_error_zero',trapped(vm(ordering,'before',(MAX,)),'division_by_zero'))
        record('first_error_overflow',trapped(vm(ordering,'after',(MAX,)),'overflow'))

        for lang,ext in [('c','c'),('rust','rs')]:
            src=wd/('imported-input.'+ext)
            shutil.copyfile(examples/'import'/('square.'+ext),src)
            imported=wd/('imported-'+lang+'.dur')
            dur('import-source',src,'--from',lang,'--out',imported)
            record('source_import_'+lang,value(vm(imported),49) and value(vm(imported,'square',(-7,)),49))
            canonical=wd/('imported-'+lang+'.durir')
            canonical.write_bytes(dur('ir',imported))
            restored=wd/('imported-'+lang+'-recovered.dur')
            dur('recover',canonical,'--out',restored)
            record('import_recovery_'+lang,structural_ir(dur('ir',restored))==
                   structural_ir(canonical.read_bytes()) and value(vm(restored),49))

        # Exercise the metadata-free IR6 route on the packaged compiler.
        for lang, suffix, snippet in [
            ('c', 'c', 'int64_t main(void) { return ~0 & 7 ^ 1; }'),
            ('rust', 'rs', 'fn main() -> i64 { !0i64 & 7i64 ^ 1i64 }'),
        ]:
            foreign=wd/f'bitwise-input.{suffix}'
            foreign.write_bytes(snippet.encode('ascii'))
            restored=wd/f'bitwise-source-{lang}.dur'
            dur('import-source',foreign,'--from',lang,'--out',restored)
            wire=dur('ir',restored)
            record('source_import_ir6_'+lang,wire.startswith(b'DURIR 6 i64-checked') and value(vm(restored),6))

        imported=wd/'python-source-mask.dur'
        dur('import-source',examples/'import'/'mask.py','--from','python','--out',imported)
        wire=dur('ir',imported)
        record('source_import_ir6_python',wire.startswith(b'DURIR 6 i64-checked') and value(vm(imported),8) and value(vm(imported,'mask',(-1,0)),0))

        # Test the real locked project path, not a simulated package manager.
        for lang,suffix in [('rust','rs'),('python','py')]:
            dest=wd/f'literal-shift-{lang}.dur'
            dur('import-source',examples/'import'/f'literal_shift.{suffix}','--from',lang,'--out',dest)
            record(f'literal shift:{lang}',dur('ir',dest).startswith(b'DURIR 7 i64-checked') and value(vm(dest),42))
        project=wd/'dpm-smoke';dur('new',project)
        dur('project','lock',project);dur('project','check',project)
        dur('project','build',project)
        result=json.loads(dur('project','run',project))
        record('dpm_locked_project',value(result,42) and value(vm(project/'project.durir'),42) and (project/'dur.lock').read_bytes().startswith(b'DURLOCK 1\n'))

        suite=wd/'dpm-suite';dur('new',suite)
        (suite/'main.dur').write_bytes(b'int test_b(){return 0;} int test_a(){return 7-7;} int main(){return 42;}\n')
        dur('project','lock',suite)
        before={p.name:p.read_bytes() for p in suite.iterdir()}
        report=json.loads(dur('project','test',suite))
        record('dpm_test_suite',report['profile']=='genesis-project-test-v1' and report['status']=='passed' and report['passed']==2 and report['failed']==0 and [r['name'] for r in report['tests']]==['test_a','test_b'])
        record('dpm_test_read_only',before=={p.name:p.read_bytes() for p in suite.iterdir()})

        # Signed shift counts and range semantics on the exact packaged CLI.
        shift='shift_demo.durir'
        for fn,args,want in [('shiftleft',(-1,63),MIN),('shiftleft',(MAX,0),MAX),('shiftright',(-7,1),-4),('shiftright',(MIN,63),-1),('shiftright',(MAX,63),0)]:
            record(f'IR7:{fn}:{args}',value(vm(shift,fn,args),want))
        for fn,args,kind in [('shiftleft',(1,63),'overflow'),('shiftleft',(1,-1),'invalid_shift'),('shiftright',(-1,64),'invalid_shift'),('shiftleft',(MIN,1),'overflow')]:
            record(f'IR7:{fn}:{args}:{kind}',trapped(vm(shift,fn,args),kind))

        # Native executables are generated exclusively from shipped demo data
        # and the release compiler. Each target must produce the exact decimal.
        for src,want in [('morph_demo.durir',42),('nested_demo.durir',4),('divrem_demo.durir',-32),('bitwise_demo.durir',11),('shift_demo.durir',22),('logical_demo.durir',42),('bool_demo.durir',42),('generic_demo.durir',42)]:
            for lang,ext in [('c','c'),('rust','rs'),('python','py')]:
                emitted=wd/(Path(src).stem+'.'+ext)
                dur('convert',src,'--to',lang,'--out',emitted)
                if lang=='python':
                    output=cmd([sys.executable,'-I','-B',emitted],wd)
                else:
                    # .exe is unnecessary on Unix and both paths use a native filename.
                    exe=wd/(emitted.stem+'-'+lang+('.exe' if sys.platform=='win32' else ''))
                    flags=['-std=c11','-O2'] if lang=='c' else ['--edition=2021','-O']
                    cmd([cc if lang=='c' else rustc,*flags,emitted,'-o',exe],wd)
                    output=cmd([exe],wd)
                record(f'native:{src}:{lang}',output.decode('ascii').strip()==str(want))
        record('binary_unchanged',hashlib.sha256(binary.read_bytes()).hexdigest()==binary_sha)
        return {'passed':True,'checks':len(checks),'details':checks,'version':version,
                'binary_sha256':binary_sha,
                'host':platform.system()+' '+platform.machine(),'tools':tools}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dur',type=Path,required=True)
    parser.add_argument('--examples',type=Path,default=DEFAULT_EXAMPLES)
    parser.add_argument('--cc',default='cc')
    parser.add_argument('--rustc',default='rustc')
    parser.add_argument('--report',type=Path)
    args=parser.parse_args()
    try:
        result=qualify(args.dur.resolve(strict=True),args.examples.resolve(strict=True),args.cc,args.rustc)
    except (ValueError,OSError,subprocess.SubprocessError,KeyError) as exc:
        result={'passed':False,'error':str(exc)}
    output=json.dumps(result,indent=2,sort_keys=True)+'\n'
    if args.report:
        args.report.write_text(output,encoding='utf-8')
    print(output,end='')
    return 0 if result['passed'] else 1


if __name__=='__main__':
    sys.exit(main())
