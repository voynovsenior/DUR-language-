"""Bounded mixed i64/Bool pure call-tree semantics for conditional proofs."""
import re
import sentinel
import verify_typed_scalar_tree_smt as tree
import verify_ir_equivalence as scalar
import verify_typed_i64_smt as pin

require=sentinel.require
CALL=re.compile(r"call (0|[1-9][0-9]?)")
LOCAL=re.compile(r"(bind|local) (0|[1-7])")
MAX_FUNCTIONS=8
MAX_CALL_DEPTH=8
MAX_EXPANDED=1024

def parse(ir,function,*,whole=False):
    require(type(ir) is bytes and 0<len(ir)<=sentinel.MAX_IR and ir.endswith(b"\n"),"IR size or terminator")
    require(function is None if whole else type(function) is str and sentinel.ir5_name_ok(function,True) and function!="main","selected call-tree entry")
    lines=ir[:-1].decode("ascii").split("\n")
    require(lines[0]=="DURIR 8 i64-bool-checked","noncanonical typed header")
    i=1; previous=""; functions={}
    while i<len(lines):
        fields=lines[i].split(" "); i+=1
        require(5<=len(fields)<=5+pin.MAX_ARGS and fields[0]=="fn","invalid function header")
        name=fields[1]; result=fields[4]; params=fields[5:]
        require(len(functions)<MAX_FUNCTIONS+1 and name>previous and sentinel.ir5_name_ok(name,True),"invalid inventory")
        require(result in ("i64","bool") and all(p.count(":")==1 for p in params),"invalid signature")
        pairs=[p.split(":") for p in params]
        require(len(set(p[0] for p in pairs))==len(pairs) and
                all(sentinel.ir5_name_ok(p[0],False) and p[1] in ("i64","bool") for p in pairs),"invalid parameters")
        types=[p[1] for p in pairs]
        require(name!="main" or (not types and result=="i64"),"main signature")
        require(scalar.SPAN.fullmatch(fields[2]) and scalar.SPAN.fullmatch(fields[3]) and
                0<=int(fields[2])<int(fields[3])<=sentinel.MAX_SOURCE,"invalid source span")
        previous=name; ops=[]
        while i<len(lines) and lines[i]!="end":
            row=lines[i]; i+=1
            require(len(ops)<pin.MAX_OPS,"operation limit")
            if row in scalar.UNARY|scalar.BINARY|tree.COMPARE|{"not","ret"}: ops.append((row,))
            elif row in ("bool true","bool false"): ops.append(("bool",row=="bool true"))
            elif (m:=scalar.ARG.fullmatch(row)):
                n=int(m[1]); require(n<len(types),"argument outside signature"); ops.append(("arg",n))
            elif (m:=scalar.INT.fullmatch(row)):
                n=int(m[1]); require(pin.MIN<=n<=pin.MAX,"i64 literal range"); ops.append(("const",n))
            elif (m:=tree.BRANCH.fullmatch(row)): ops.append(("brfalse",int(m[1])))
            elif (m:=CALL.fullmatch(row)): ops.append(("call",int(m[1])))
            elif (m:=LOCAL.fullmatch(row)):ops.append((m[1],int(m[2])))
            else: raise sentinel.Unknown("unsupported call-tree instruction")
        require(i<len(lines),"unterminated function")
        i+=1; functions[name]=(types,result,ops)
    require("main" in functions,"missing main")
    if not whole:require(function in functions and functions.get("main")==([],"i64",[("const",0),("ret",)]),"call tree requires selected function and trivial main")
    names=list(functions); module=list(functions.values()); main=names.index("main")
    def validate(ops,types,result,start,end,depth,bound=()):
        stack=[];bound=list(bound)
        def pop(t=None):
            require(bool(stack),"call tree operand underflow")
            got=stack.pop();require(t is None or t==got,"call tree operand type mismatch");return got
        for pc in range(start,end):
            op,*a=ops[pc]
            if op=="arg":stack.append(types[a[0]])
            elif op=="local":
                require(a[0]<len(bound),"local read before immutable binding");stack.append(bound[a[0]])
            elif op=="bind":
                require(depth==0 and a[0]==len(bound) and len(stack)==1,"invalid immutable root binding")
                bound.append(pop())
            elif op=="const":stack.append("i64")
            elif op=="bool":stack.append("bool")
            elif op in scalar.UNARY:pop("i64");stack.append("i64")
            elif op in scalar.BINARY:pop("i64");pop("i64");stack.append("i64")
            elif op=="not":pop("bool");stack.append("bool")
            elif op in tree.COMPARE:
                t=pop();require(op in ("eq","ne") or t=="i64","ordered comparison requires i64");pop(t);stack.append("bool")
            elif op=="call":
                dest=a[0];require(dest<len(module) and dest!=main,"invalid call target")
                ts,r,_=module[dest]
                for t in reversed(ts):pop(t)
                stack.append(r)
            elif op=="brfalse":
                target=a[0];require(stack==["bool"] and pc>start and pc+1<target<end and depth<tree.MAX_DEPTH,"invalid terminal branch or depth")
                validate(ops,types,result,pc+1,target,depth+1,bound);validate(ops,types,result,target,end,depth+1,bound);return
            elif op=="ret":
                require(pc>start and pc+1==end and stack==[result],"invalid terminal return");return
            else:raise sentinel.Unknown("invalid operation")
        raise sentinel.Unknown("missing terminal return")
    for ts,r,ops in module:validate(ops,ts,r,0,len(ops),0)
    seen=set()
    def cost(idx,active):
        require(idx not in active and len(active)<MAX_CALL_DEPTH,"recursive or deep call graph")
        seen.add(idx);ops=module[idx][2];n=len(ops)
        for op,*a in ops:
            if op=="call":n+=cost(a[0],active+(idx,));require(n<=MAX_EXPANDED,"call expansion budget")
        return n
    if whole:
        entries={};total=0
        for selected,name in enumerate(names):
            seen.clear();expanded=cost(selected,());total+=expanded
            require(total<=4096,"whole-module expansion budget")
            ts,r,_=module[selected]
            bindings=sum(op[0]=="bind" for idx in seen for op in module[idx][2])
            entries[name]=(ts,r,{"module":module,"selected":selected,"expanded":expanded,"bindings":bindings})
        return entries
    selected=names.index(function);expanded=cost(selected,())
    bindings=sum(op[0]=="bind" for _,_,ops in module for op in ops)
    require((len(seen)>1 or bindings>0) and seen==set(range(len(module)))-{main},"unreachable helper or no calls/bindings")
    ts,r,_=module[selected]
    return ts,r,{"module":module,"selected":selected,"expanded":expanded,"bindings":bindings}

def encode(program,types,result,side):
    out=[];seq=0; module=program["module"]
    def define(value,error,t):
        nonlocal seq
        seq+=1;v,e=f"{side}cv{seq}",f"{side}ce{seq}"
        out.extend((f"(define-fun {v} () {tree.sort(t)} {value})",f"(define-fun {e} () (_ BitVec 2) {error})"))
        return v,e,t
    def function(idx,arguments):
        ts,r,ops=module[idx];locals_=[];local_errors=[]
        def branch(start,end):
            stack=[]
            for pc in range(start,end):
                op,*a=ops[pc]
                if op=="arg":stack.append((arguments[a[0]][0],tree.OK,ts[a[0]]));continue
                if op=="bind":
                    v,e,t=stack.pop();locals_.append((v,tree.OK,t));local_errors.append(e);continue
                if op=="local":stack.append(locals_[a[0]]);continue
                if op=="const":stack.append((pin.bv(a[0]),tree.OK,"i64"));continue
                if op=="bool":stack.append((str(a[0]).lower(),tree.OK,"bool"));continue
                if op=="ret":return stack.pop()
                if op=="brfalse":
                    c,ce,_=stack.pop();y,ye,_=branch(pc+1,a[0]);n,ne,_=branch(a[0],end)
                    return define(f"(ite {c} {y} {n})",f"(ite (distinct {ce} {tree.OK}) {ce} (ite {c} {ye} {ne}))",r)
                if op=="call":
                    arity=len(module[a[0]][0]);args=stack[-arity:] if arity else []
                    if arity:del stack[-arity:]
                    v,e,t=function(a[0],args)
                    for _,ae,_ in reversed(args):e=f"(ite (distinct {ae} {tree.OK}) {ae} {e})"
                    stack.append(define(v,e,t));continue
                if op in scalar.UNARY|{"not"}:
                    x,xe,t=stack.pop();v,own=(f"(not {x})",tree.OK) if op=="not" else pin.term(op,x)
                    error=f"(ite (distinct {xe} {tree.OK}) {xe} {own})"
                else:
                    y,ye,_=stack.pop();x,xe,t=stack.pop()
                    if op in tree.COMPARE:
                        smtop={"eq":"=","ne":"distinct","lt":"bvslt","le":"bvsle","gt":"bvsgt","ge":"bvsge"}[op]
                        v,own,t=f"({smtop} {x} {y})",tree.OK,"bool"
                    else:v,own=pin.term(op,x,y)
                    error=f"(ite (distinct {xe} {tree.OK}) {xe} (ite (distinct {ye} {tree.OK}) {ye} {own}))"
                stack.append(define(v,error,t))
            raise sentinel.Unknown("invalid admitted call tree")
        v,e,t=branch(0,len(ops))
        # Bindings execute eagerly even if unused; no replay of initialized expressions.
        # Branch arms inherit immutable values and may not bind.
        if local_errors:
            for le in reversed(local_errors):e=f"(ite (distinct {le} {tree.OK}) {le} {e})"
            return define(v,e,t)
        return v,e,t
    root=function(program["selected"],[(f"a{i}",tree.OK,t) for i,t in enumerate(types)])
    return out,root

def concrete(program,args):
    module=program["module"]
    def run(idx,args):
        _,_,ops=module[idx];stack=[];locals_=[];pc=0
        while pc<len(ops):
            op,*a=ops[pc];pc+=1
            if op=="arg":stack.append(args[a[0]])
            elif op=="bind":locals_.append(stack.pop())
            elif op=="local":stack.append(locals_[a[0]])
            elif op in ("const","bool"):stack.append(a[0])
            elif op=="ret":return "returned",stack.pop()
            elif op=="brfalse":
                if not stack.pop():pc=a[0]
            elif op=="call":
                n=len(module[a[0]][0]);xs=stack[-n:] if n else []
                if n:del stack[-n:]
                kind,v=run(a[0],xs)
                if kind=="trapped":return kind,v
                stack.append(v)
            elif op=="not":stack.append(not stack.pop())
            elif op in tree.COMPARE:
                b=stack.pop();x=stack.pop()
                stack.append({"eq":x==b,"ne":x!=b,"lt":x<b,"le":x<=b,"gt":x>b,"ge":x>=b}[op])
            else:
                b=None if op in scalar.UNARY else stack.pop();x=stack.pop();v=scalar.checked_constant(op,x,b)
                if v is None:
                    if op in ("div","rem") and b==0:kind="division_by_zero"
                    elif op in ("shl","shr") and not 0<=b<=63:kind="invalid_shift"
                    else:kind="overflow"
                    return "trapped",kind
                stack.append(v)
        raise sentinel.Unknown("no concrete terminal")
    return run(program["selected"],args)
