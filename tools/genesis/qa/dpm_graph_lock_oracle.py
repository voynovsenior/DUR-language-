#!/usr/bin/env python3
"""Independent exact graph lock lifecycle and prior native solver reproduction."""
import argparse,hashlib,json,os,stat,subprocess,tempfile
from pathlib import Path

def H(data):return hashlib.sha256(data).hexdigest()
def snapshot(root):
    out={}
    for p in (root,*root.rglob('*')):
        m=p.lstat();key=str(p.relative_to(root));data=os.readlink(p) if stat.S_ISLNK(m.st_mode) else H(p.read_bytes()) if stat.S_ISREG(m.st_mode) else None;out[key]=(m.st_mode,m.st_mtime_ns,data)
    return out

def catalog(rows):return ('DURREGISTRY 1\n'+''.join(f'package {n} {v} {p}\n' for n,v,p in sorted(rows,key=lambda x:(x[0],tuple(map(int,x[1].split('.'))),x[2])))).encode()
def graph(cp,rows,edges):return ('DURGRAPH 1\n'+f'catalog {cp}\n'+''.join(f'node {p}\n'+''.join(f'require {n} {s}\n' for n,s in sorted(edges.get(p,()))) for p in sorted(row[2] for row in rows))).encode()
def plan(lock,cp,gp,roots,rows,edges,order):return ('DURGRAPHLOCK 1\n'+f'project-lock {lock}\ncatalog {cp}\ngraph {gp}\n'+''.join(f'root {n} {s}\n' for n,s in sorted(roots))+''.join(f'package {n} {v} {p}\n' for n,v,p in sorted(rows))+''.join(f'edge {owner} {n} {s}\n' for owner,entries in sorted(edges.items()) for n,s in sorted(entries))+''.join(f'order {n}\n' for n in order)).encode()
def receipt(expected,action,lock,cp,gp):
    lines=expected.splitlines();count=lambda prefix:sum(line.startswith(prefix) for line in lines)
    return {'profile':'genesis-typed-external-graph-lock-v1','action':action,'project_lock_sha256':lock,'catalog_sha256':cp,'graph_sha256':gp,'graph_lock_sha256':H(expected),'root_count':count(b'root '),'package_count':count(b'package '),'edge_count':count(b'edge '),'file':'dur.graphlock','canonical_plan_verified':True,'active_dependencies_changed':False,'package_native_dependencies':False,'linked':False,'signature_verified':False,'executed':False,'wrote_files':action=='locked'}

def qualify(exes,ref):
    counts={}
    def add(k):counts[k]=counts.get(k,0)+1
    def run(exe,*a):return subprocess.run([exe,'typed',*map(str,a)],capture_output=True,timeout=30)
    def prior(*a):
        c=run(ref,*a);assert c.returncode==0 and not c.stderr,c;add('prior_native_invocation');return c.stdout
    with tempfile.TemporaryDirectory(prefix='dur-dpm-graph-lock-') as td:
        base=Path(td);registry=base/'registry';registry.mkdir();rows=[];bodies={}
        def make(folder,name,version='1.0.0'):
            root=base/folder;root.mkdir(parents=True,exist_ok=True);(root/'dur.project').write_bytes(f'DURPROJECT 2\nname {name}\nversion {version}\nprofile typed\nentry main.dur\n'.encode());(root/'main.dur').write_bytes(b'int main(){return 42;}');prior('project','lock',root);return root,H((root/'dur.lock').read_bytes())
        def package(folder,name,version):
            root,lock=make(folder,name,version);prior('project','build',root);prior('project','pack',root,'--lock-sha256',lock,'--budget','100');raw=(root/'project.durpkg').read_bytes();pin=H(raw);bodies[pin]=raw;(registry/f'{pin}.durpkg').write_bytes(raw);return name,version,pin
        a1=package('a1','alpha','1.0.0');a2=package('a2','alpha','2.0.0');b1=package('b1','beta','1.0.0');b2=package('b2','beta','2.0.0');g1=package('g1','gamma','1.0.0');rows=[a1,a2,b1,b2,g1];cp=H(catalog(rows));app,lock=make('app','app');manifest=base/'graph.drg';dest=app/'dur.graphlock';(app/'dur.deps').write_bytes(f'DURDEPS 1\nproject-lock {lock}\n'.encode());(app/'dur.deps.next').write_bytes(b'unchanged separately staged sentinel')
        def configure(edges):
            data=graph(cp,rows,edges);manifest.write_bytes(data);return data,H(data)
        complex_edges={a2[2]:[('beta','=2.0.0')],a1[2]:[('beta','=1.0.0')],g1[2]:[('beta','=1.0.0')]};graph_bytes,gp=configure(complex_edges);roots=[('alpha','>=1.0.0,<3.0.0'),('gamma','=1.0.0')];expected=plan(lock,cp,gp,roots,[a1,b1,g1],{'alpha':[('beta','=1.0.0')],'gamma':[('beta','=1.0.0')]},['beta','alpha','gamma'])
        def args(op,root=app,reg=registry,lp=lock,catalog_pin=cp,gfile=manifest,graph_pin=None,budget='100'):
            return ('project',op,root,'--lock-sha256',lp,'--registry',reg,'--catalog-sha256',catalog_pin,'--graph',gfile,'--graph-sha256',gp if graph_pin is None else graph_pin,'--budget',budget)
        def lock_cmd(exe,rr,flags=(),**kw):return run(exe,*args('deps-graph-lock',**kw),*[v for n,s in rr for v in ('--require',n,s)],*flags)
        def verify_cmd(exe,pin,flags=(),**kw):
            aa=args('deps-verify-graph-lock',**kw);return run(exe,*aa[:-2],'--graph-lock-sha256',pin,*aa[-2:],*flags)
        def refuse(op,reason=None,rr=None,pin=None,**kw):
            before=snapshot(base)
            for exe in exes:
                c=lock_cmd(exe,roots if rr is None else rr,**kw) if op=='lock' else verify_cmd(exe,H(expected) if pin is None else pin,**kw);assert c.returncode!=0 and c.stderr and not c.stdout,c
                if reason:assert reason in c.stderr,(reason,c)
                assert snapshot(base)==before;add('no_write_refusal')
        def check(prior_plan,rr,which,root=app,reg=registry,lp=lock,catalog_pin=cp):
            target=root/'dur.graphlock';assert not target.exists();before=snapshot(root);outside=snapshot(reg);g_before=manifest.read_bytes();c=lock_cmd(exes[which],rr,root=root,reg=reg,lp=lp,catalog_pin=catalog_pin);assert c.returncode==0 and not c.stderr,c;assert json.loads(c.stdout)==receipt(prior_plan,'locked',lp,catalog_pin,gp);assert target.read_bytes()==prior_plan
            after=snapshot(root);assert set(after)-set(before)=={'dur.graphlock'} and all(after[k]==before[k] for k in before if k!='.');assert snapshot(reg)==outside and manifest.read_bytes()==g_before;add('atomic_no_clobber_graph_lock')
            for exe in exes:
                full=snapshot(base);v=verify_cmd(exe,H(prior_plan),root=root,reg=reg,lp=lp,catalog_pin=catalog_pin);assert v.returncode==0 and not v.stderr and json.loads(v.stdout)==receipt(prior_plan,'verified',lp,catalog_pin,gp),v;assert snapshot(base)==full;add('independent_pin_exact_read_only_verification')
            return target
        # First compare explicit independent expected plan with actual prior CLI.
        actual=prior(*args('deps-resolve-graph'),*[x for n,s in roots for x in ('--require',n,s)]);assert actual==expected;add('prior_exact_plan_equivalence')
        for i in range(2):
            check(expected,list(reversed(roots)) if i else roots,i);refuse('lock',b'already exists');dest.unlink()
        refuse('verify');dest.mkdir();refuse('verify');refuse('lock',b'already exists');dest.rmdir();dest.write_bytes(b'old staged lock');refuse('lock',b'already exists');dest.unlink()
        # Empty roots/empty selected result and a deterministic highest single root.
        for rr,selected,ed,ordered in [([],[],{},[]),([('alpha','=2.0.0')],[a2,b2],{'alpha':[('beta','=2.0.0')]},['beta','alpha'])]:
            ex=plan(lock,cp,gp,rr,selected,ed,ordered);assert prior(*args('deps-resolve-graph'),*[x for n,s in rr for x in ('--require',n,s)])==ex;add('prior_exact_plan_equivalence');check(ex,rr,1);dest.unlink()
        check(expected,roots,0);refuse('verify',pin='0'*64);refuse('verify',pin=H(expected).upper());refuse('verify',flags=('--require','extra','=1.0.0'));refuse('verify',flags=('--out',base/'forbidden.out'))
        for kw in [{'lp':'0'*64},{'catalog_pin':'0'*64},{'graph_pin':'0'*64},{'budget':'1'},{'budget':'01'},{'gfile':base/'missing'}]:refuse('verify',**kw)
        # A fresh digest matching forged lock bytes is not sufficient: recomputation must match.
        malformed=[expected+b'X',expected[:-1],expected.replace(b'DURGRAPHLOCK 1',b'DURGRAPHLOCK 2'),expected.replace(f'catalog {cp}'.encode(),b'catalog '+b'0'*64),expected.replace(b'root alpha >=1.0.0,<3.0.0',b'root alpha =2.0.0'),expected.replace(b'root gamma =1.0.0',b'root gamma =1.0.0\nroot gamma =1.0.0'),expected.replace(b'root alpha >=1.0.0,<3.0.0',b'root alpha  >=1.0.0,<3.0.0'),expected.replace(b'root alpha >=1.0.0,<3.0.0\nroot gamma =1.0.0',b'root gamma =1.0.0\nroot alpha >=1.0.0,<3.0.0'),expected.replace(b'order beta\norder alpha',b'order alpha\norder beta'),expected.replace(b'edge alpha beta =1.0.0\n',b''),expected.replace(a1[2].encode(),a2[2].encode()),b'X'*32769]
        for bad in malformed:dest.write_bytes(bad);refuse('verify',pin=H(bad));dest.write_bytes(expected)
        # Actually valid alternate solution rejected when not the deterministic one.
        simple_bytes,gp=configure({});rr=[('alpha','>=1.0.0,<3.0.0')];highest=plan(lock,cp,gp,rr,[a2],{},['alpha']);lower=plan(lock,cp,gp,rr,[a1],{},['alpha']);dest.write_bytes(lower);refuse('verify',reason=b'differs from canonical regenerated graph plan',pin=H(lower));dest.unlink();check(highest,rr,0);dest.unlink();manifest.write_bytes(graph_bytes);gp=H(graph_bytes)
        check(expected,roots,1);saved=manifest.read_bytes();manifest.write_bytes(saved+b'X');refuse('verify');manifest.write_bytes(saved);src=app/'main.dur';original=src.read_bytes();src.write_bytes(original+b' ');refuse('verify');src.write_bytes(original);pk=registry/f'{a1[2]}.durpkg';saved=pk.read_bytes();pk.write_bytes(saved+b'X');refuse('verify');pk.write_bytes(saved);dest.unlink()
        # Missing/no-solution/wrong pins refuse publication without creating files.
        for kw in [{'lp':'0'*64},{'catalog_pin':'0'*64},{'graph_pin':'0'*64},{'budget':'1'},{'budget':'01'},{'gfile':base/'missing'},{'flags':('--out',base/'forbidden.out')}]:refuse('lock',**kw)
        refuse('lock',rr=[('missing','=1.0.0')]);refuse('lock',rr=[('alpha','=2.0.0'),('gamma','=1.0.0')]);refuse('lock',rr=[('alpha','*')]);refuse('lock',rr=[('alpha','=1.0.0'),('alpha','=1.0.0')])
        if os.name!='nt':
            outside=base/'outside';outside.write_bytes(expected);dest.symlink_to(outside);refuse('lock',b'already exists');refuse('verify');dest.unlink();assert outside.read_bytes()==expected
        # Guard publication roots, including ancestor aliases, independently of catalog shape.
        overlap=base/'overlap';overlap,m_lock=make('overlap','overlap');refuse('lock',b'inside registry root',root=overlap,reg=overlap,lp=m_lock)
        nested,n_lock=make('overlap/nested/app','nested');refuse('lock',b'inside registry root',root=nested,reg=overlap,lp=n_lock)
        if os.name!='nt':
            alias=base/'overlap-alias';alias.symlink_to(overlap/'nested',target_is_directory=True);refuse('lock',b'inside registry root',root=alias/'app',reg=overlap,lp=n_lock)
        # Registry below project is read-only and sibling publication is safe.
        parent,p_lock=make('parent','parent');child=parent/'registry';child.mkdir();[(child/f'{row[2]}.durpkg').write_bytes(bodies[row[2]]) for row in rows];p_expected=plan(p_lock,cp,gp,roots,[a1,b1,g1],{'alpha':[('beta','=1.0.0')],'gamma':[('beta','=1.0.0')]},['beta','alpha','gamma']);check(p_expected,roots,0,root=parent,reg=child,lp=p_lock);assert (app/'dur.deps.next').read_bytes()==b'unchanged separately staged sentinel'
        assert not (base/'forbidden.out').exists() and not any(p.name.startswith('.dur-pending-') for p in base.rglob('*'))
    return counts
if __name__=='__main__':
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('--dur',type=Path,required=True);p.add_argument('--genesis',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);a=p.parse_args();exes=[a.dur.resolve(strict=True),a.genesis.resolve(strict=True)];ref=a.reference.resolve(strict=True);result=qualify(exes,ref);print(json.dumps({'profile':'genesis-typed-external-graph-lock-v1','dur_sha256':H(exes[0].read_bytes()),'genesis_sha256':H(exes[1].read_bytes()),'reference_sha256':H(ref.read_bytes()),'counts':result,'cases':sum(result.values()),'passed':True},indent=2,sort_keys=True))
