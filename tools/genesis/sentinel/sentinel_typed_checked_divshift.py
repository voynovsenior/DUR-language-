"""Actual signed division and shift leaves with independent guard and ABI decoding."""
import hashlib
import struct
import sentinel
import sentinel_typed_checked_shift_comp as shared
ARM=shared.ARM;X64=shared.X64
arm=shared.arm;elf=shared.elf;macho=shared.macho
require=sentinel.require
A=shared.A;B=shared.B;C=shared.C;P=shared.P
PROFILES={ARM:"dur3-l5-ir8-divshift-macho-arm64-v1",X64:"dur3-l5-ir8-divshift-elf-x86_64-v1"}
SCOPE=("Selected pure signed i64 (a/b)<<c, (a/b)>>c, (a<<b)/c, (a>>b)/c. "
       "Exact decoded zero-divisor and MIN/-1 guards, signed SDIV or sign-extended IDIV, full count and reverse-shift guards, "
       "ordered first faults, exact result and ABI pointer/status. Safely guarded pure division may be delayed past a count guard; "
       "no VM trace/fuel equivalence. ISA signed truncation semantics are explicit premises. Valid stack/return and writable aligned "
       "output disjoint from code and live stack. Faults share status1/no-store. Not linked code, unwind semantics, "
       "native ARM execution, source correctness, other symbols or whole-program proof.")
KINDS={"divshl":("div","shl"),"divshr":("div","shr"),"shldiv":("shl","div"),"shrdiv":("shr","div")}
ARM_CODES={
 "divshl":(0xd2f00009,0xaa0003e8,0xeb09001f,0x52800020,0xba410820,0x1a9f17e9,0xb4000161,0x37000149,0xf100fc5f,0x54000108,0x9ac10d09,0x9ac22128,0x9ac2290a,0xeb09015f,0x54000061,0x2a1f03e0,0xf9000068,0xd65f03c0),
 "divshr":(0xd2f00009,0xaa0003e8,0xeb09001f,0x52800020,0xba410820,0x1a9f17e9,0xb4000101,0x370000e9,0xf101005f,0x540000a2,0x9ac10d08,0x2a1f03e0,0x9ac22908,0xf9000068,0xd65f03c0),
 "shldiv":(0xf100fc3f,0x54000069,0x52800020,0xd65f03c0,0x9ac12008,0x9ac12909,0xeb00013f,0x54000060,0x52800020,0xd65f03c0,0xd2f00009,0x52800020,0xeb09011f,0xba410840,0x1a9f17e9,0xb40000a2,0x35000089,0x9ac20d08,0x2a1f03e0,0xf9000068,0xd65f03c0),
 "shrdiv":(0xf100fc3f,0x54000069,0x52800020,0xd65f03c0,0x9ac12808,0xd2f00009,0x52800020,0xeb09011f,0xba410840,0x1a9f17e9,0xb40000a2,0x35000089,0x9ac20d08,0x2a1f03e0,0xf9000068,0xd65f03c0)}
X64_CODES={k:bytes.fromhex(v) for k,v in {
 "divshl":"49 89 d0 48 b8 00 00 00 00 00 00 00 80 48 31 f8 48 89 f2 48 f7 d2 48 09 c2 0f 94 c0 48 85 f6 74 29 84 c0 75 25 48 89 f8 48 99 48 f7 fe 49 83 f8 3f 77 17 48 89 c2 48 89 ce 44 89 c1 48 d3 e2 48 89 d7 48 d3 ff 48 39 c7 74 06 b8 01 00 00 00 c3 48 89 16 31 c0 c3",
 "divshr":"49 89 d0 48 b8 00 00 00 00 00 00 00 80 48 31 f8 48 89 f2 48 f7 d2 48 09 c2 0f 94 c0 48 85 f6 74 12 84 c0 75 0e 48 89 f8 48 99 48 f7 fe 49 83 f8 3f 76 06 b8 01 00 00 00 c3 48 89 ca 44 89 c1 48 d3 f8 48 89 02 31 c0 c3",
 "shldiv":"48 83 fe 3f 77 17 49 89 c8 48 89 f1 48 89 f8 48 d3 e0 48 89 c6 48 d3 fe 48 39 fe 74 06 b8 01 00 00 00 c3 48 b9 00 00 00 00 00 00 00 80 48 31 c1 48 89 d6 48 f7 d6 48 09 ce 0f 94 c1 48 85 d2 74 dc 84 c9 75 d8 48 89 d1 48 99 48 f7 f9 49 89 00 31 c0 c3",
 "shrdiv":"48 83 fe 3f 76 06 b8 01 00 00 00 c3 49 89 c8 89 f1 48 d3 ff 48 b8 00 00 00 00 00 00 00 80 48 31 f8 48 89 d1 48 f7 d1 48 09 c1 0f 94 c0 48 85 d2 74 d4 84 c0 75 d0 48 89 f8 48 89 d1 48 99 48 f7 f9 49 89 00 31 c0 c3"}.items()}
def parse_module(ir,name,target):return shared.parse(ir,name,target,KINDS,ARM_CODES,X64_CODES)[0]

def decode(actual,target,arm_codes=ARM_CODES,x64_codes=X64_CODES):
    sizes={len(v)*4 for v in arm_codes.values()} if target==ARM else {len(v) for v in x64_codes.values()}
    require(target in PROFILES and type(actual) is bytes and len(actual) in sizes,"invalid division machine extent")
    ins={};sx=shared.sx
    if target==ARM:
        for i,(w,) in enumerate(struct.iter_unpack("<I",actual)):
            pc=4*i;nxt=pc+4;rd,rn,rm=w&31,(w>>5)&31,(w>>16)&31
            if rd!=31 and w&0xffe0fc00 in (0xab000000,0xeb000000):
                require(rd==8 and rn in (0,8) and rm in (1,2),"invalid checked arithmetic operands")
                op=("add" if w&0xffe0fc00==0xab000000 else "sub",rd,rn,rm)
            elif w==0xd2f00009:op=("min",9)
            elif w==0xaa0003e8:op=("move",8,0)
            elif w in (0xeb09001f,0xeb09011f):op=("mincmp",rn,rm)
            elif w&0xfffffc1f==0xba410800:
                require(rn in (1,2),"invalid conditional compare operand");op=("ccmn",rn)
            elif w==0x1a9f17e9:op=("cset",9)
            elif w&0xff000000==0xb4000000:
                require(rd in (1,2),"invalid zero divisor branch");op=("zero-branch",rd,pc+4*sx((w>>5)&0x7ffff,19))
            elif w&0xfff80000==0x37000000:
                require(rd==9,"invalid predicate bit branch");op=("bad-branch",rd,pc+4*sx((w>>5)&0x3fff,14))
            elif w&0xff000000==0x35000000:
                require(rd==9,"invalid predicate word branch");op=("bad-branch",rd,pc+4*sx((w>>5)&0x7ffff,19))
            elif w&0xffc0001f==0xf100001f:
                imm=(w>>10)&0xfff;require(imm in (63,64) and rn in (1,2),"invalid count comparison");op=("countcmp",rn,imm)
            elif w&0xffe0fc00 in (0x9ac02000,0x9ac02800):
                require(rd in (8,9,10) and rn in (0,8,9) and rm in (1,2),"invalid shift operands")
                op=("shl" if w&0xffe0fc00==0x9ac02000 else "shr",rd,rn,rm)
            elif w&0xffe0fc1f==0xeb00001f:
                require(rn in (8,9,10) and rm in (0,8,9),"invalid reverse-shift operands");op=("compare",rn,rm)
            elif w&0xffe08000==0x9b008000:
                ra=(w>>10)&31
                require(rd in (8,9) and rn==9 and rm in (1,2) and ra==8,"invalid MSUB operands")
                op=("msub-rem",rd,rn,rm,ra)
            elif w&0xffe0fc00==0x9ac00c00:
                require(rd in (8,9) and rn==8 and rm in (1,2),"invalid SDIV operands");op=("div",rd,rn,rm)
            elif w&0xff000010==0x54000000:
                cc=w&15;require(cc in (0,1,2,3,6,7,8,9),"unsupported conditional branch")
                op=("branch",cc,pc+4*sx((w>>5)&0x7ffff,19))
            elif w==0x52800020:op=("status",1)
            elif w==0x2a1f03e0:op=("status",0)
            elif w in (0xf9000068,0xf9000069):op=("store",rd,3)
            elif w==0xd65f03c0:op=("ret",)
            else:raise sentinel.Unknown("unsupported ARM division instruction")
            ins[pc]=(nxt,op)
        initial={0:A,1:B,2:C,3:P}
    else:
        pc=0
        while pc<len(actual):
            start=pc;raw=actual[pc:pc+3];two=raw[:2]
            if two in (b"\x48\xb8",b"\x48\xb9"):
                require(actual[pc+2:pc+10]==b"\0"*7+b"\x80","invalid minimum constant");op=("min",actual[pc+1]-0xb8);pc+=10
            elif len(raw)==3 and raw[0] in (0x48,0x4c) and raw[1] in (0x01,0x29):
                mod=raw[2]>>6;rd=raw[2]&7;rs=((raw[2]>>3)&7)+(8 if raw[0]==0x4c else 0)
                require(mod==3 and ((rd,rs)==(7,6) or rd in (0,2) and rs==8),"invalid checked arithmetic operands")
                op=("add" if raw[1]==1 else "sub",rd,rd,rs);pc+=3
            elif raw in (b"\x48\x31\xf8",b"\x48\x31\xc1"):
                op=("guard-xor",raw[2]&7,(raw[2]>>3)&7);pc+=3
            elif raw in (b"\x48\xf7\xd1",b"\x48\xf7\xd2",b"\x48\xf7\xd6"):
                op=("guard-not",raw[2]&7);pc+=3
            elif raw in (b"\x48\x09\xc1",b"\x48\x09\xc2",b"\x48\x09\xce",b"\x48\x09\xc6"):
                op=("guard-or",raw[2]&7,(raw[2]>>3)&7);pc+=3
            elif raw in (b"\x0f\x94\xc0",b"\x0f\x94\xc1"):
                op=("sete",raw[2]&7);pc+=3
            elif raw in (b"\x48\x85\xf6",b"\x48\x85\xd2"):
                op=("testzero",raw[2]&7);pc+=3
            elif two in (b"\x84\xc0",b"\x84\xc9"):
                op=("testbyte",raw[1]&7);pc+=2
            elif two==b"\x48\x99":op=("cqo",);pc+=2
            elif raw in (b"\x48\xf7\xfe",b"\x48\xf7\xf9"):
                op=("idiv",raw[2]&7);pc+=3
            elif two in (b"\x48\x83",b"\x49\x83"):
                require(pc+4<=len(actual) and raw in (b"\x48\x83\xfe",b"\x49\x83\xf8") and actual[pc+3]==63,"invalid count compare")
                op=("countcmp",6 if raw[0]==0x48 else 8,63);pc+=4
            elif actual[pc] in (0x70,0x71,0x74,0x75,0x76,0x77):
                require(pc+2<=len(actual),"truncated x86 branch");op=("branch",actual[pc],pc+2+sx(actual[pc+1],8));pc+=2
            elif two in (b"\x48\x89",b"\x49\x89"):
                require(len(raw)==3,"truncated move/store");mod=raw[2]>>6;rs=(raw[2]>>3)&7;rd=(raw[2]&7)+(8 if raw[0]==0x49 else 0)
                require(rs in (0,1,2,6,7) and rd in (0,1,2,6,7,8),"invalid move/store fields")
                if mod==3:op=("move",rd,rs)
                else:
                    require(mod==0 and rd in (0,1,2,6,8),"invalid store address");op=("store",rs,rd)
                pc+=3
            elif two==b"\x89\xf1":op=("move32",1,6);pc+=2
            elif raw==b"\x44\x89\xc1":op=("move32",1,8);pc+=3
            elif two==b"\x48\xd3":
                require(len(raw)==3,"truncated shift");mod,group,rd=raw[2]>>6,(raw[2]>>3)&7,raw[2]&7
                require(mod==3 and group in (4,7) and rd in (0,2,6,7),"invalid shift fields");op=("shl" if group==4 else "shr",rd,rd,1);pc+=3
            elif raw in (b"\x48\x39\xc7",b"\x48\x39\xfe",b"\x48\x39\xd7"):
                op=("compare",raw[2]&7,(raw[2]>>3)&7);pc+=3
            elif actual[pc:pc+5]==b"\xb8\x01\0\0\0":op=("status",1);pc+=5
            elif two==b"\x31\xc0":op=("status",0);pc+=2
            elif actual[pc]==0xc3:op=("ret",);pc+=1
            else:raise sentinel.Unknown("unsupported x64 division instruction")
            ins[start]=(pc,op)
        initial={7:A,6:B,2:C,1:P}
    for _,(nxt,op) in ins.items():
        if op[0] in ("branch","zero-branch","bad-branch"):require(nxt in ins and op[-1] in ins,"invalid branch target")
    return ins,initial

def machine_paths(actual,target,arm_codes=ARM_CODES,x64_codes=X64_CODES):
    ins,initial=decode(actual,target,arm_codes,x64_codes);visited=set();paths=set()
    def walk(pc,regs,flag,guards,arith,status,stores,active):
        require(pc in ins and pc not in active and len(active)<len(ins),"invalid/cyclic symbolic CFG")
        visited.add(pc);active=active+(pc,);nxt,op=ins[pc];kind=op[0];new=dict(regs)
        def reg(n):
            require(n in regs and type(regs[n]) is tuple,"uninitialized register");return regs[n]
        def scalar(v):
            require(v[0] in ("arg","div","rem","shl","shr","add","sub"),"not signed scalar");return v
        def cont(regs=regs,flag=flag,arith=arith,status=status,stores=stores):
            walk(nxt,regs,flag,guards,arith,status,stores,active)
        def branch(pred,pol,dst):
            walk(dst,regs,flag,guards+((pred,pol),),arith,status,stores,active)
            walk(nxt,regs,flag,guards+((pred,not pol),),arith,status,stores,active)
        def divguard(l,r):
            require((("divzero",r),False) in guards and (("divoverflow",l,r),False) in guards,"unguarded signed division")
        if kind=="min":new[op[1]]=("min",);cont(new)
        elif kind=="move":new[op[1]]=reg(op[2]);cont(new)
        elif kind=="move32":new[op[1]]=("lo32",scalar(reg(op[2])));cont(new)
        elif kind=="mincmp":
            require(reg(op[2])==("min",),"wrong minimum compare");cont(flag=("minequal",scalar(reg(op[1]))))
        elif kind=="ccmn":
            require(flag and flag[0]=="minequal","conditional compare lacks MIN equality")
            cont(flag=("bad",("divoverflow",flag[1],scalar(reg(op[1])))))
        elif kind=="cset":
            require(flag and flag[0]=="bad","CSET lacks overflow predicate");new[op[1]]=("bool",flag[1]);cont(new)
        elif kind=="zero-branch":branch(("divzero",scalar(reg(op[1]))),True,op[2])
        elif kind=="bad-branch":
            pred=reg(op[1]);require(pred[0]=="bool","branch not on CSET predicate");branch(pred[1],True,op[2])
        elif kind=="guard-xor":
            require(reg(op[1])==("min",),"XOR guard missing MIN constant");new[op[1]]=("xor-min",scalar(reg(op[2])));cont(new,None)
        elif kind=="guard-not":new[op[1]]=("not",scalar(reg(op[1])));cont(new,None)
        elif kind=="guard-or":
            lhs,rhs=reg(op[1]),reg(op[2]);require(lhs[0]=="not" and rhs[0]=="xor-min","wrong OR overflow guard operands")
            pred=("divoverflow",rhs[1],lhs[1]);new[op[1]]=("guard-or",pred);cont(new,("bad",pred))
        elif kind=="sete":
            require(flag and flag[0]=="bad","SETE lacks overflow guard flags")
            new[op[1]]=("partial8",reg(op[1]),flag[1]);cont(new)
        elif kind=="testzero":cont(flag=("zero",("divzero",scalar(reg(op[1])))))
        elif kind=="testbyte":
            v=reg(op[1]);require(v[0]=="partial8","TEST byte not from SETE");cont(flag=("booltest",v[2]))
        elif kind=="cqo":new[2]=("signhigh",scalar(reg(0)));cont(new,None)
        elif kind=="idiv":
            l,r=scalar(reg(0)),scalar(reg(op[1]));require(reg(2)==("signhigh",l),"IDIV dividend not exact sign extension")
            divguard(l,r);new[0]=("div",l,r);new[2]=("rem",l,r);cont(new,None)
        elif kind=="div":
            _,rd,rn,rm=op;l,r=scalar(reg(rn)),scalar(reg(rm));divguard(l,r);new[rd]=("div",l,r);cont(new,None)
        elif kind=="msub-rem":
            _,rd,rq,rr,ra=op;q=scalar(reg(rq));r=scalar(reg(rr));l=scalar(reg(ra))
            require(q==("div",l,r),"MSUB does not use matching quotient, divisor and original dividend")
            divguard(l,r);new[rd]=("rem",l,r);cont(new,None)
        elif kind in ("add","sub"):
            _,rd,rn,rm=op;expr=(kind,scalar(reg(rn)),scalar(reg(rm)));new[rd]=expr
            cont(new,("arith-overflow",expr),arith+(expr,))
        elif kind=="countcmp":cont(flag=("count",scalar(reg(op[1])),op[2]))
        elif kind in ("shl","shr"):
            _,rd,rn,rc=op;value=scalar(reg(rn));count=reg(rc)
            if count[0]=="lo32":count=count[1]
            count=scalar(count);require((("invalid",count),False) in guards,"shift without full-width valid count")
            if kind=="shr" and value[0]=="shl" and value[2]==count:new[rd]=("roundtrip",value);cont(new,None)
            else:
                expr=(kind,value,count);new[rd]=expr;cont(new,None,arith+(expr,))
        elif kind=="compare":
            lhs,rhs=reg(op[1]),reg(op[2]);require(lhs[0]=="roundtrip" and lhs[1][1]==rhs,"wrong reverse-shift comparison")
            cont(flag=("shift-overflow",lhs[1]))
        elif kind=="branch":
            cc,dst=op[1:];require(flag is not None,"branch lacks predicate")
            if flag[0]=="count":
                if target==ARM:
                    require((flag[2]==63 and cc in (8,9)) or (flag[2]==64 and cc in (2,3)),"count condition mismatch");pol=cc in (8,2)
                else:require(cc in (0x76,0x77),"count condition mismatch");pol=cc==0x77
                pred=("invalid",flag[1])
            elif flag[0]=="arith-overflow":
                require(cc in ((6,7) if target==ARM else (0x70,0x71)),"arithmetic overflow condition mismatch")
                pred=("overflow",flag[1]);pol=cc in (6,0x70)
            elif flag[0]=="shift-overflow":
                require(cc in ((0,1) if target==ARM else (0x74,0x75)),"shift condition mismatch")
                pred=("overflow",flag[1]);pol=cc in (1,0x75)
            else:
                require(target==X64 and flag[0] in ("zero","booltest") and cc in (0x74,0x75),"invalid division branch")
                pred=flag[1];pol=cc==(0x74 if flag[0]=="zero" else 0x75)
            branch(pred,pol,dst)
        elif kind=="status":new[0]="status:"+str(op[1]);cont(new,None if target==X64 else flag,status=op[1])
        elif kind=="store":
            require(reg(op[2])==P,"wrong result pointer");cont(stores=stores+(scalar(reg(op[1])),))
        elif kind=="ret":
            require(status in (0,1) and regs.get(0)=="status:"+str(status),"missing/overwritten status")
            row=(guards,arith,status,stores);require(row not in paths,"duplicate path");paths.add(row)
        else:raise sentinel.Unknown("unsupported division symbolic instruction")
    walk(0,initial,None,(),(),None,(),());require(visited==set(ins),"unaccounted instructions")
    return paths

def expected_paths(kind,kinds_table=KINDS):
    paths=set()
    def evaluate(op,l,r,g,a):
        if op in ("div","rem"):
            for pred in (("divzero",r),("divoverflow",l,r)):
                paths.add((g+((pred,True),),a,1,()));g+=((pred,False),)
            # Guarded pure division may be omitted on a later failed count guard.
            return (op,l,r),g,a
        if op in ("add","sub"):
            v=(op,l,r);a+=(v,);pred=("overflow",v)
            paths.add((g+((pred,True),),a,1,()));return v,g+((pred,False),),a
        pred=("invalid",r);paths.add((g+((pred,True),),a,1,()));g+=((pred,False),)
        v=(op,l,r);a+=(v,)
        if op=="shl":
            pred=("overflow",v);paths.add((g+((pred,True),),a,1,()));g+=((pred,False),)
        return v,g,a
    p,q=kinds_table[kind];v,g,a=evaluate(p,A,B,(),());v,g,a=evaluate(q,v,C,g,a);paths.add((g,a,0,(v,)))
    return paths

def check(ir,obj,name,target,kinds_table=KINDS,arm_codes=ARM_CODES,x64_codes=X64_CODES,profiles=PROFILES,scope=SCOPE):
    report={"profile":profiles.get(target,"unsupported"),"target":target,"scope":scope,"symbol":("_dur8_" if target==ARM else "dur8_")+str(name),"status":"UNVERIFIED"}
    offset=None
    try:
        require(type(obj) is bytes and len(obj)<=sentinel.MAX_OBJECT,"invalid object")
        entries,kinds=shared.parse(ir,name,target,kinds_table,arm_codes,x64_codes);kind=kinds[name];_,code,span=entries[name]
        report.update(ir_sha256=hashlib.sha256(ir).hexdigest(),object_sha256=hashlib.sha256(obj).hexdigest())
        if target==ARM:actual,offset=macho.selected_bytes(obj,entries,name);size=arm.verify(actual,code)
        else:actual,offset=elf.function_bytes(obj,entries,name);size=elf.verify(actual,code)
        paths=machine_paths(actual,target,arm_codes,x64_codes);require(paths==expected_paths(kind,kinds_table),"decoded machine/source ordered division paths differ")
        report.update(status="VERIFIED_LEAF",proof_kind="checked-"+kind,source_span=span,object_offset=offset,checked_bytes=size,
                      symbolic_path_count=len(paths),failure_path_count=len(paths)-1,success_path_count=1,
                      trap_status=1,trap_store_count=0,original_abi_pointer_provenance=True)
    except (sentinel.Unknown,UnicodeError,TypeError,ValueError) as err:
        report["reason"]=str(err)[:256]
        if offset is not None and getattr(err,"offset",None) is not None:report.update(instruction_offset=err.offset,object_offset=offset+err.offset)
    return report
