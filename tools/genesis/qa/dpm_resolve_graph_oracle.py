#!/usr/bin/env python3
"""Independent immutable-branch DAG solver and native CLI exact graph-plan oracle."""
import argparse,hashlib,json,os,stat,subprocess,tempfile
from pathlib import Path

def H(data):return hashlib.sha256(data).hexdigest()
def snapshot(root):
    out={}
    for p in (root,*root.rglob('*')):
        m=p.lstat();key=str(p.relative_to(root));data=os.readlink(p) if stat.S_ISLNK(m.st_mode) else H(p.read_bytes()) if stat.S_ISREG(m.st_mode) else None;out[key]=(m.st_mode,m.st_mtime_ns,data)
    return out

def ver(v):return tuple(int(x) for x in v.split('.'))
def catalog(rows):return ('DURREGISTRY 1\n'+''.join(f'package {n} {v} {p}\n' for n,v,p in sorted(rows,key=lambda x:(x[0],ver(x[1]),x[2])))).encode()
def graph(catalog_pin,rows,edges):return ('DURGRAPH 1\n'+f'catalog {catalog_pin}\n'+''.join(f'node {p}\n'+''.join(f'require {n} {s}\n' for n,s in sorted(edges.get(p,()))) for p in sorted(row[2] for row in rows))).encode()
def admits(candidate,spec):
    if spec.startswith('>='):
        lo,hi=spec[2:].split(',<');return ver(lo)<=ver(candidate)<ver(hi)
    return ver(candidate)==ver(spec[1:])

def order(selected,edges):
    # Kahn ordering, dependencies before owners; lexical tie break.
    todo=set(selected);out=[]
    while todo:
        ready=sorted(n for n in todo if all(target not in todo for target,_ in edges.get(selected[n][2],())))
        if not ready:return None
        out.append(ready[0]);todo.remove(ready[0])
    return out
class SearchLimit(Exception):pass
def solve(rows,edges,roots,limit=4096):
    states=0;by_name={n:sorted((row for row in rows if row[0]==n),key=lambda row:ver(row[1]),reverse=True) for n,_,_ in rows}
    def visit(selected):
        nonlocal states
        states+=1
        if states>limit:raise SearchLimit
        constraints={}
        for name,spec in [*roots,*[edge for row in selected.values() for edge in edges.get(row[2],())]]:constraints.setdefault(name,[]).append(spec)
        if len(constraints)>8 or any(n not in constraints or not all(admits(row[1],s) for s in constraints[n]) for n,row in selected.items()):return None
        pending=sorted(set(constraints)-set(selected))
        if not pending:return selected if order(selected,edges) is not None else None
        name=pending[0]
        for row in by_name.get(name,()):
            if all(admits(row[1],spec) for spec in constraints[name]):
                result=visit({**selected,name:row})
                if result is not None:return result
        return None
    try:return visit({}),states
    except SearchLimit:return 'UNKNOWN',states-1

def plan(lock,catpin,graphpin,selected,edges,roots):
    parts=['DURGRAPHLOCK 1',f'project-lock {lock}',f'catalog {catpin}',f'graph {graphpin}']
    parts.extend(f'root {n} {s}' for n,s in sorted(roots));parts.extend(f'package {n} {v} {p}' for n,v,p in sorted(selected.values()))
    parts.extend(f'edge {owner} {n} {s}' for owner,row in sorted(selected.items()) for n,s in sorted(edges.get(row[2],())))
    parts.extend(f'order {n}' for n in order(selected,edges));return ('\n'.join(parts)+'\n').encode()

def qualify(exes,ref):
    counts={}
    def add(k):counts[k]=counts.get(k,0)+1
    def run(exe,*a):return subprocess.run([exe,'typed',*map(str,a)],capture_output=True,timeout=30)
    def prior(*a):
        c=run(ref,*a);assert c.returncode==0 and not c.stderr,c;add('prior_native_invocation');return c.stdout
    with tempfile.TemporaryDirectory(prefix='dur-dpm-graph-') as td:
        base=Path(td);registry=base/'registry';registry.mkdir();rows=[];bodies={}
        def make(folder,name,version,body=b'int main(){return 42;}'):
            root=base/folder;root.mkdir();(root/'dur.project').write_bytes(f'DURPROJECT 2\nname {name}\nversion {version}\nprofile typed\nentry main.dur\n'.encode());(root/'main.dur').write_bytes(body);prior('project','lock',root);return root,H((root/'dur.lock').read_bytes())
        def package(folder,name,version,reg=registry):
            root,lock=make(folder,name,version);prior('project','build',root);prior('project','pack',root,'--lock-sha256',lock,'--budget','100');raw=(root/'project.durpkg').read_bytes();pin=H(raw);bodies[pin]=raw;(reg/f'{pin}.durpkg').write_bytes(raw);return name,version,pin
        for name,versions in [('alpha',['1.0.0','2.0.0']),('beta',['1.0.0','2.0.0','3.0.0']),('gamma',['1.0.0','2.0.0']),('delta',['1.0.0'])]:
            for version in versions:rows.append(package(f'{name}-{version}',name,version))
        for i in range(9):rows.append(package(f'chain-{i}',f'chain-{i}','1.0.0'))
        pins={(n,v):p for n,v,p in rows};catpin=H(catalog(rows));app,lock=make('app','app','1.0.0');manifest=base/'graph.drg';active_graphpin=''
        def edge(name,version,*requirements):return pins[(name,version)],list(requirements)
        def set_graph(edges,source=rows,cp=catpin):
            nonlocal active_graphpin
            data=graph(cp,source,edges);manifest.write_bytes(data);active_graphpin=H(data);return data
        def command(exe,roots,*,reg=registry,cp=catpin,gp=None,gfile=manifest,lockarg=lock,budget='100',flags=()):
            return run(exe,'project','deps-resolve-graph',app,'--lock-sha256',lockarg,'--registry',reg,'--catalog-sha256',cp,'--graph',gfile,'--graph-sha256',active_graphpin if gp is None else gp,'--budget',budget,*[x for n,s in roots for x in ('--require',n,s)],*flags)
        def refuse(roots,reason=None,**kw):
            before=snapshot(base)
            for exe in exes:
                c=command(exe,roots,**kw);assert c.returncode!=0 and c.stderr and not c.stdout,c
                if reason:assert reason in c.stderr,(reason,c)
                assert snapshot(base)==before;add('no_write_refusal')
        def positive(edges,roots,source=rows,reg=registry,cp=catpin):
            set_graph(edges,source,cp);selected,states=solve(source,edges,roots);assert isinstance(selected,dict),(roots,selected,states);expected=plan(lock,cp,active_graphpin,selected,edges,roots);before=snapshot(base)
            for exe in exes:
                for rr in (roots,list(reversed(roots))):
                    c=command(exe,rr,reg=reg,cp=cp);assert c.returncode==0 and not c.stderr and c.stdout==expected,(rr,expected,c);assert snapshot(base)==before;add('canonical_graph_plan')
            return selected,states
        both=[('alpha','>=1.0.0,<3.0.0'),('delta','=1.0.0')]
        edges=dict([edge('alpha','2.0.0',('beta','>=2.0.0,<4.0.0')),edge('alpha','1.0.0',('beta','=1.0.0')),edge('delta','1.0.0',('beta','=1.0.0'))]);selected,states=positive(edges,both);assert selected['alpha'][1]=='1.0.0' and selected['beta'][1]=='1.0.0' and states>5;add('backtracking_confirmed')
        diamond=dict([edge('alpha','2.0.0',('beta','>=1.0.0,<4.0.0'),('gamma','=1.0.0')),edge('gamma','1.0.0',('beta','>=1.0.0,<3.0.0'))]);selected,_=positive(diamond,[('alpha','=2.0.0')]);assert selected['beta'][1]=='2.0.0' and order(selected,diamond)==['beta','gamma','alpha'];add('shared_transitive_constraint_confirmed')
        cycle=dict([edge('alpha','2.0.0',('beta','=2.0.0')),edge('beta','2.0.0',('alpha','>=1.0.0,<3.0.0'))]);selected,_=positive(cycle,[('alpha','>=1.0.0,<3.0.0')]);assert selected['alpha'][1]=='1.0.0' and len(selected)==1;add('cyclic_choice_backtracked')
        set_graph(cycle);refuse([('alpha','=2.0.0')],b'no acyclic solution');positive(cycle,[])
        self_cycle=dict([edge('alpha','2.0.0',('alpha','=2.0.0'))]);set_graph(self_cycle);refuse([('alpha','=2.0.0')],b'no acyclic solution')
        conflict=dict([edge('alpha','2.0.0',('beta','=1.0.0')),edge('delta','1.0.0',('beta','=2.0.0'))]);set_graph(conflict);refuse([('alpha','=2.0.0'),('delta','=1.0.0')],b'no acyclic solution')
        absent=dict([edge('alpha','2.0.0',('missing','=1.0.0'))]);set_graph(absent);refuse([('alpha','=2.0.0')],b'no acyclic solution')
        chain=dict(edge(f'chain-{i}','1.0.0',(f'chain-{i+1}','=1.0.0')) for i in range(8));set_graph(chain);refuse([('chain-0','=1.0.0')],b'no acyclic solution');selected,_=positive(chain,[('chain-1','=1.0.0')]);assert len(selected)==8;add('closure_cap_confirmed')
        # Multiple deterministic small DAGs with independently computed plans.
        for i in range(8):
            ed=dict([edge('alpha','2.0.0',('beta',f'>={1+i%3}.0.0,<4.0.0')),edge('beta','3.0.0',('gamma','>=1.0.0,<3.0.0')),edge('gamma','2.0.0',('delta','=1.0.0'))]);positive(ed,[('alpha','=2.0.0')]);positive(ed,[('beta','=3.0.0'),('alpha','=2.0.0')])
        data=set_graph(diamond);ok=[('alpha','=2.0.0')]
        for kwargs in [{'cp':'0'*64},{'gp':'0'*64},{'gp':active_graphpin.upper()},{'lockarg':'0'*64},{'budget':'1'},{'budget':'01'},{'gfile':base/'missing'},{'flags':('--require','incomplete')},{'flags':('--out',base/'forbidden.out')}]:refuse(ok,**kwargs)
        for roots in [[('alpha','=2.0.0'),('alpha','=2.0.0')],[('alpha','*')],[('alpha','>=2.0.0,<1.0.0')],[('alpha','='+('1.'*2000)+'1')],[('alpha','=4294967296.0.0')],[('alpha','=2.0.0')]+[(f'chain-{i}','=1.0.0') for i in range(8)]]:refuse(roots)
        nodes=sorted(p for _,_,p in rows);head=f'DURGRAPH 1\ncatalog {catpin}\n'.encode();allnodes=b''.join(f'node {p}\n'.encode() for p in nodes)
        malformed=[b'',data[:-1],b'NOPE'+data[4:],data+b'\n',head+allnodes[:-70],head+b'node '+b'0'*64+b'\n'+allnodes,head+allnodes+f'node {nodes[-1]}\n'.encode(),head+b''.join(f'node {p}\n'.encode() for p in reversed(nodes)),head+b'require beta =1.0.0\n'+allnodes,head+f'node {nodes[0]}\nrequire beta =1.0.0\nrequire beta =2.0.0\n'.encode()+b''.join(f'node {p}\n'.encode() for p in nodes[1:]),head+f'node {nodes[0]}\nrequire gamma =1.0.0\nrequire beta =2.0.0\n'.encode()+b''.join(f'node {p}\n'.encode() for p in nodes[1:]),head+f'node {nodes[0]}\nrequire beta ^1.0.0\n'.encode()+b''.join(f'node {p}\n'.encode() for p in nodes[1:]),data.replace(catpin.encode(),b'0'*64,1),b'X'*16385]
        # More than eight outgoing edges or 64 total across complete catalog.
        over_edges=dict((p,[(f'z{i}','=1.0.0') for i in range(9)]) for p in nodes[:1]);malformed.append(graph(catpin,rows,over_edges))
        over_total=dict((p,[(f'z{i}','=1.0.0') for i in range(8)]) for p in nodes[:9]);malformed.append(graph(catpin,rows,over_total))
        for bad in malformed:manifest.write_bytes(bad);refuse(ok,gp=H(bad));manifest.write_bytes(data)
        # Graph/canonical catalog and source were independently pinned.
        pth=registry/f'{rows[0][2]}.durpkg';saved=pth.read_bytes();pth.write_bytes(saved+b'X');refuse(ok);pth.write_bytes(saved);pth.unlink();refuse(ok);pth.write_bytes(saved)
        src=app/'main.dur';original=src.read_bytes();src.write_bytes(original+b' ');refuse(ok);src.write_bytes(original)
        if os.name!='nt':
            other=base/'graph-copy';other.write_bytes(data);manifest.unlink();manifest.symlink_to(other);refuse(ok);manifest.unlink();manifest.write_bytes(data);assert other.read_bytes()==data
        # Real finite exponentially branching fixture: seven four-version names
        # followed by a missing lexical-last root, reaches 4096 states (UNKNOWN).
        search_reg=base/'search-reg';search_reg.mkdir();many=[]
        for i in range(7):
            for version in range(4):many.append(package(f'search-{i}-{version}',f'search-{i}',f'{version}.0.0',search_reg))
        many_roots=[(f'search-{i}','>=0.0.0,<4.0.0') for i in range(7)]+[('zz-missing','=1.0.0')];cp=H(catalog(many));set_graph({},many,cp);result,states=solve(many,{},many_roots);assert result=='UNKNOWN' and states==4096;refuse(many_roots,b'resolution unknown',reg=search_reg,cp=cp);add('search_limit_confirmed')
        assert not (base/'forbidden.out').exists() and not any(p.name.startswith('.dur-pending-') for p in base.rglob('*'))
    return counts
if __name__=='__main__':
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('--dur',type=Path,required=True);p.add_argument('--genesis',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);a=p.parse_args();exes=[a.dur.resolve(strict=True),a.genesis.resolve(strict=True)];ref=a.reference.resolve(strict=True);result=qualify(exes,ref);print(json.dumps({'profile':'genesis-typed-pinned-external-dependency-graph-v1','dur_sha256':H(exes[0].read_bytes()),'genesis_sha256':H(exes[1].read_bytes()),'reference_sha256':H(ref.read_bytes()),'counts':result,'cases':sum(result.values()),'passed':True},indent=2,sort_keys=True))
