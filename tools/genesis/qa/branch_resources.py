#!/usr/bin/env python3
"""Independent trusted scalar branch depth/resource/compatibility probes."""
import argparse
import ctypes
import json
from pathlib import Path
import subprocess
import tempfile

MIN,MAX=-(1<<63),(1<<63)-1
SENTINEL=0x5a5a1234567


def require(ok,msg):
    if not ok:
        raise AssertionError(msg)


def run(argv,ok=True):
    p=subprocess.run([str(x) for x in argv],capture_output=True,timeout=60)
    if ok:
        require(p.returncode==0,f"{argv}: {p.stderr.decode(errors='replace')}")
    else:
        require(p.returncode!=0,f"unexpected admission: {argv}")
    return p


def balanced_sum(n):
    if n==1:
        return "1"
    return "("+balanced_sum(n//2)+"+"+balanced_sum(n-n//2)+")"


def write(path,s):
    path.write_text(s,encoding="utf-8")
    return path


def branch(condition,yes="1",no="0"):
    return f"int choose(int x) {{if ({condition}) {{return {yes};}} else {{return {no};}}}} int main() {{return choose(0);}}\n"


def ext_calls(n,conditions=1,operator="||"):
    defs=["int f00(int x) {return x;}"]
    for k in range(1,n+1):
        defs.append(f"int f{k:02}(int x) {{return f{k-1:02}(x)+f{k-1:02}(x);}}")
    cond=f" {operator} ".join(f"x == {i}" for i in range(conditions))
    return "\n".join(defs)+"\n"+branch(cond,yes=f"f{n:02}(0)")


def wire_functions(raw):
    lines=raw.decode("ascii").splitlines()
    funcs=[]
    for row in lines[1:]:
        if row.startswith("fn "):
            name=row.split()[1]
            funcs.append((name,[]))
        elif row!="end":
            funcs[-1][1].append(row)
    return funcs


def wire_depth(ops):
    def depth(lo,hi):
        for pc in range(lo,hi):
            if ops[pc].startswith("brfalse "):
                j=int(ops[pc].split()[1])
                require(pc+1<j<hi,"invalid terminal target")
                return 1+max(depth(pc+1,j),depth(j,hi))
            if ops[pc]=="ret":
                require(pc+1==hi,"trailing terminal ops")
                return 0
        return 0
    return depth(0,len(ops))


def expanded_cost(funcs,name):
    values={}
    def cost(idx):
        if idx not in values:
            ops=funcs[idx][1]
            values[idx]=len(ops)+sum(cost(int(op.split()[1])) for op in ops if op.startswith("call "))
        return values[idx]
    return cost(next(i for i,f in enumerate(funcs) if f[0]==name))


def compare_legacy(old,new,repo):
    count=0
    for fixture in ("fixture.dur",*(f"fixture-ir{i}.dur" for i in range(2,8))):
        src=repo/"tools/genesis/llvm"/fixture
        for args in (["ir"],*(["llvm","--target",t] for t in
                    ("x86_64-linux","arm64-linux","arm64-macos")),
                    *(["convert","--to",t] for t in ("c","rust","python"))):
            # CLI syntax is verb,input,flags.
            a=run([old,args[0],src,*args[1:]]).stdout
            b=run([new,args[0],src,*args[1:]]).stdout
            require(a==b,f"legacy output changed {fixture} {args}")
            count+=1
    return count


def native_check(dur,llvm,src,wd,func,argc,vectors,oracle):
    c=wd/(src.stem+".c"); ir=wd/(src.stem+".ll")
    run([dur,"convert",src,"--to","c","--out",c])
    args=",".join(f"int64_t a{i}" for i in range(argc))
    values=",".join(f"a{i}" for i in range(argc))
    with c.open("a") as out:
        out.write(f"\nint branch_probe({args}, int64_t *out) {{dur_result r=dur_fn_{func}({values});if(!r.ok)return 1;*out=r.value;return 0;}}\n")
    c_lo=wd/(src.stem+"-c0.so"); c_hi=wd/(src.stem+"-c2.so")
    for opt,lib in (("-O0",c_lo),("-O2",c_hi)):
        run(["cc","-std=c11",opt,"-shared","-fPIC","-Wall","-Wextra","-Werror",
             "-Wno-error=unused-function","-fsanitize=undefined","-fno-sanitize-recover=all",c,"-o",lib])
    run([dur,"llvm",src,"--target","x86_64-linux","--out",ir])
    run([llvm/"opt","-passes=verify","-disable-output",ir])
    llvm_lib=wd/(src.stem+"-llvm.so"); obj=wd/(src.stem+".o")
    run([llvm/"llc","-O2","-filetype=obj","-relocation-model=pic",ir,"-o",obj])
    run(["cc","-shared",obj,"-o",llvm_lib])
    tested=0
    for lib,symbol in [(c_lo,"branch_probe"),(c_hi,"branch_probe"),(llvm_lib,"dur3_"+func)]:
        f=getattr(ctypes.CDLL(str(lib)),symbol)
        f.argtypes=[ctypes.c_int64]*argc+[ctypes.POINTER(ctypes.c_int64)]
        f.restype=ctypes.c_int32
        for args in vectors:
            out=ctypes.c_int64(SENTINEL)
            status=f(*args,ctypes.byref(out))
            try: want=(0,oracle(*args))
            except ArithmeticError: want=(1,SENTINEL)
            require((status,out.value)==want,f"{lib} {args}: {(status,out.value)} != {want}")
            tested+=1
    return tested


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dur",required=True,type=Path)
    p.add_argument("--baseline",required=True,type=Path)
    p.add_argument("--repo",required=True,type=Path)
    p.add_argument("--llvm-bin",required=True,type=Path)
    a=p.parse_args()
    dur,old,repo,llvm=(v.resolve() for v in (a.dur,a.baseline,a.repo,a.llvm_bin))
    checks={}
    with tempfile.TemporaryDirectory(prefix="genesis-branch-audit-") as raw:
        wd=Path(raw)
        for operator in ("||","&&"):
            for n in (16,17):
                cond=f" {operator} ".join(f"x == {i}" for i in range(n))
                src=write(wd/f"depth-{operator[0]}-{n}.dur",branch(cond))
                if n==16:
                    funcs=wire_functions(run([dur,"ir",src]).stdout)
                    ops=dict(funcs)["choose"]
                    require(wire_depth(ops)==16,"expected exact expanded branch depth 16")
                    checks[f"depth {operator} 16"]=len(ops)
                else:
                    p=run([dur,"ir",src],False)
                    checks[f"depth {operator} 17 refusal"]=p.stderr.decode(errors="replace").strip()
        cond=" || ".join(f"x=={i}" for i in range(16))
        near=write(wd/"near4096.dur",branch(cond,yes=balanced_sum(125)))
        funcs=wire_functions(run([dur,"ir",near]).stdout)
        ops=dict(funcs)["choose"]
        require(len(ops)==4066 and wire_depth(ops)==16,(len(ops),wire_depth(ops)))
        checks["expanded function accepted ops"]=len(ops)
        over=write(wd/"over4096.dur",branch(cond,yes=balanced_sum(126)))
        checks["expanded function refusal"]=run([dur,"ir",over],False).stderr.decode(errors="replace").strip()
        # Pad the admitted OR tree with a checked immutable prefix, so the
        # exact maximum counts include the prefix rather than only the leaves.
        for extra in (False,True):
            prefix="int z="+("~" if extra else "")+balanced_sum(15)+";"
            exactsrc=branch(cond,yes=balanced_sum(125)).replace("{if", "{"+prefix+"if",1)
            exact=write(wd/f"exact-ops-{extra}.dur",exactsrc)
            if extra:
                checks["function 4097 refusal"]=run([dur,"ir",exact],False).stderr.decode(errors="replace").strip()
            else:
                f=wire_functions(run([dur,"ir",exact]).stdout)
                require(len(dict(f)["choose"])==4096,"expected exact op bound")
                checks["function 4096 admitted"]=4096
        for n,ncond,good in ((12,2,True),(12,3,False),(13,1,True),(13,2,False)):
            src=write(wd/f"budget{n}-{ncond}.dur",ext_calls(n,ncond))
            label=f"call DAG n={n}, OR leaves={ncond}"
            if good:
                funcs=wire_functions(run([dur,"ir",src]).stdout)
                cost=expanded_cost(funcs,"choose")
                shield=json.loads(run([dur,"shield",src,"--function","choose"]).stdout)
                require(cost==shield["max_fuel"] and cost<=65536,(cost,shield))
                run([dur,"shield",src,"--function","choose","--budget",cost])
                run([dur,"shield",src,"--function","choose","--budget",cost-1],False)
                checks[label]=cost
            else:
                checks[label]=run([dur,"ir",src],False).stderr.decode(errors="replace").strip()
        # Exact expanded-call budget: cost(f_n)=6*2^n-5. Seven calls
        # f13,f11,...,f1 plus six adds cost 65517; 19 unary ~ give 65536.
        defs=["int f00(int x) {return x;}"]
        for k in range(1,14):
            defs.append(f"int f{k:02}(int x) {{return f{k-1:02}(x)+f{k-1:02}(x);}}")
        summed="+".join(f"f{k:02}(0)" for k in range(13,0,-2))
        for unary in (19,20):
            expr=("~("*unary)+summed+(")"*unary)
            src=write(wd/f"exact-expanded-{unary}.dur","\n".join(defs)+f"\nint main(){{return {expr};}}\n")
            if unary==19:
                f=wire_functions(run([dur,"ir",src]).stdout)
                require(expanded_cost(f,"main")==65536,"expected exact expanded operation budget")
                shield=json.loads(run([dur,"shield",src,"--budget",65536]).stdout)
                require(shield["max_fuel"]==65536,"static budget mismatch")
                run([dur,"shield",src,"--budget",65535],False)
                result=json.loads(run([dur,"run",src,"--fuel",65536]).stdout)
                require(result["outcome"]=="returned" and result["fuel_used"]==65536,result)
                checks["expanded budget 65536 admitted/executed"]=65536
            else:
                checks["expanded budget 65537 refusal"]=run([dur,"ir",src],False).stderr.decode(errors="replace").strip()
        src=write(wd/"fuel.dur","int choose(int a,int b){if(a==0 || 1/b>0){return 9;}else{return 7;}} int main(){return choose(0,0);}\n")
        def vm(x,y,fuel):
            return json.loads(run([dur,"run",src,"--function","choose","--arg",x,
                                   "--arg",y,"--fuel",fuel,"--trace",64]).stdout)
        skipped=vm(0,0,6); require(skipped["outcome"]=="returned" and skipped["value"]=="9"
                                    and skipped["fuel_used"]==6,skipped)
        exhausted=vm(1,0,6); trapped=vm(1,0,7); selected=vm(1,1,12)
        require(exhausted["trap"]["kind"]=="fuel_exhausted" and exhausted["fuel_used"]==6,exhausted)
        require(trapped["trap"]["kind"]=="division_by_zero" and trapped["fuel_used"]==7,trapped)
        require(exhausted["trap"]["pc"]==trapped["trap"]["pc"],"fuel trap not at actual arithmetic")
        require(trapped["trace"][-1]["phase"]=="before" and trapped["trace"][-1]["op"]=="Div",
                trapped["trace"][-1])
        require(selected["outcome"]=="returned" and selected["value"]=="9" and selected["fuel_used"]==12,selected)
        checks["short-circuit fuel cases"]=[6,6,7,12]
        # Trusted ordinary scalar arithmetic; finite ABI checks, not machine proof.
        checks["native near-boundary C O0/O2 + LLVM O2"]=native_check(
            dur,llvm,near,wd,"choose",1,[(x,) for x in (-1,0,1,7,15,16,MAX)],
            lambda x:125 if 0<=x<16 else 0)
        def oracle(x,y):
            if x==0: return 9
            if y==0: raise ArithmeticError
            return 9 if y==1 else 7
        checks["native short-circuit C O0/O2 + LLVM O2"]=native_check(
            dur,llvm,src,wd,"choose",2,[(x,y) for x in (MIN,-1,0,1,MAX)
                                     for y in (MIN,-2,-1,0,1,2,MAX)],oracle)
    checks["legacy byte-identical IR1-7 x seven outputs"]=compare_legacy(old,dur,repo)
    print(json.dumps(checks,indent=2,sort_keys=True))


if __name__=="__main__":
    main()
