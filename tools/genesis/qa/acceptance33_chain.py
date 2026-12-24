#!/usr/bin/env python3
"""Independent pinned DCS1/DCT1 typed local data-state multi-batch replay oracle."""
from __future__ import annotations
import argparse,collections,hashlib,json,struct,tempfile
from pathlib import Path
import acceptance32 as a
def digest(data):return hashlib.sha256(data).digest()
def sha(data):return digest(data).hex()
def state0(contract,value):
    raw=struct.pack('<q',value);head=digest(b'DURCHAIN-GENESIS-STATE-v1\0'+contract+raw)
    return b'DCS1'+contract+struct.pack('<Q',0)+raw+head
def batch(state,gas,inputs):return b'DCT1'+digest(state)+struct.pack('<QI',gas,len(inputs))+struct.pack('<'+'q'*len(inputs),*inputs)
def state_next(contract,old,wire,sequence,value,gas):
    head=digest(b'DURCHAIN-TRANSITION-HEAD-v1\0'+digest(old)+digest(wire)+struct.pack('<QqQ',sequence,value,gas))
    return b'DCS1'+contract+struct.pack('<Qq',sequence,value)+head
def snapshot(root):
    return tuple((str(p.relative_to(root)),('link',str(p.readlink())) if p.is_symlink() else ('file',p.read_bytes()) if p.is_file() else ('dir',None)) for p in sorted(root.iterdir()))
def fold(initial,inputs,mode):
    value=initial;gas=0
    for operand in inputs:
        if mode=='branch':
            gas+=6 if operand==0 else 8
            if operand:value=a.checked(value+operand)
        elif mode=='divide':value=a.quotient(value,operand);gas+=4
        elif mode=='add':value=a.checked(value+operand);gas+=4
        else:raise ValueError(mode)
    return value,gas
def qualify(binary,reference,reference_supports_chain=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True)
    counts=collections.Counter();details={}
    def check(ok,k,d):
        if not ok:raise AssertionError((k,d))
        counts[k]+=1
    with tempfile.TemporaryDirectory(prefix='dur-chain-authority-') as td:
        root=Path(td)
        def run(*args,exe=binary,reject=False):return a.invoke([exe,'chain',*args],root,reject=reject)
        def contract(name,expr):
            src=root/(name+'.dur');src.write_text(f'int transition(int current,int operand){{{expr}}} int main(){{return 0;}}')
            path=src.with_suffix('.durir');path.write_bytes(a.invoke([binary,'typed','ir',src],root));return path,digest(path.read_bytes())
        def init(path,pin,value,dest,reject=False,exe=binary):
            before=snapshot(dest);raw=run('init',path,'--contract-sha256',pin,'--value',str(value),'--into',dest,reject=reject,exe=exe)
            expected=before if reject else tuple(x for x in snapshot(dest) if x[0]!='state.dcs')
            check(before==expected,'init-no-other-writes',dest.name);return raw if reject else json.loads(raw)
        def mkbatch(state,gas,inputs,dest,reject=False,pin=None):
            before=snapshot(dest);pin=pin or sha(state.read_bytes())
            raw=run('batch',state,'--state-sha256',pin,'--gas',str(gas),*[x for i in inputs for x in ('--input',str(i))],'--into',dest,reject=reject)
            expected=before if reject else tuple(x for x in snapshot(dest) if x[0]!='batch.dct')
            check(before==expected,'batch-no-other-writes',dest.name);return raw if reject else json.loads(raw)
        def pins(contract,state,wire):return [sha(x.read_bytes()) for x in (contract,state,wire)]
        def flags(ps):return ['--contract-sha256',ps[0],'--state-sha256',ps[1],'--batch-sha256',ps[2]]
        def replay(contract,state,wire,dest,ps=None,reject=False):
            before=snapshot(dest);inputs=[p.read_bytes() for p in (contract,state,wire)]
            raw=run('replay',contract,state,wire,*flags(ps or pins(contract,state,wire)),'--into',dest,reject=reject)
            expected=before if reject else tuple(x for x in snapshot(dest) if x[0]!='state.dcs')
            check(before==expected,'replay-no-other-writes',dest.name);check(inputs==[p.read_bytes() for p in (contract,state,wire)],'replay-input-readonly',dest.name)
            return raw if reject else json.loads(raw)
        def verify(contract,state,wire,nextstate,ps=None,reject=False):
            paths=(contract,state,wire,nextstate);before=[p.read_bytes() for p in paths]
            raw=run('verify',*paths,*flags(ps or pins(contract,state,wire)),reject=reject)
            check(before==[p.read_bytes() for p in paths],'verify-readonly',nextstate.name);return raw if reject else json.loads(raw)
        def mkdir(name):
            p=root/name;p.mkdir();return p
        def success(contract,ident,state,inputs,budget,seq,initial,mode,tag):
            p=mkdir(tag+'-batch');report=mkbatch(state,budget,inputs,p);wire=p/'batch.dct';raw=batch(state.read_bytes(),budget,inputs)
            check(wire.read_bytes()==raw and report['batch_sha256']==sha(raw) and report['previous_state_sha256']==sha(state.read_bytes()) and report['input_count']==len(inputs),'canonical-batch',tag)
            val,gas=fold(initial,inputs,mode);nextseq=seq+len(inputs);static=len(inputs)*(10 if mode=='branch' else 4)
            expected=state_next(ident,state.read_bytes(),raw,nextseq,val,gas);nextdir=mkdir(tag+'-next');r=replay(contract,state,wire,nextdir);nextstate=nextdir/'state.dcs'
            check(nextstate.read_bytes()==expected and r['profile']=='genesis-local-chain-v1' and r['action']=='replayed' and r['value']==str(val) and r['sequence']==str(nextseq) and r['head_sha256']==expected[-32:].hex() and r['state_sha256']==sha(expected) and r['static_gas']==static and r['gas_used']==gas,'canonical-replay',tag)
            if reference_supports_chain:
                priornext=mkdir(tag+'-prior-next')
                priorreport=json.loads(run('replay',contract,state,wire,*flags(pins(contract,state,wire)),'--into',priornext,exe=reference))
                check(priorreport==r and (priornext/'state.dcs').read_bytes()==expected,'prior-replay-bytes',tag)
            v=verify(contract,state,wire,nextstate)
            check(v['action']=='verified' and {k:x for k,x in v.items() if k!='action'}=={k:x for k,x in r.items() if k!='action'},'verified',tag)
            rep=mkdir(tag+'-repeat');rr=replay(contract,state,wire,rep)
            check(rr==r and (rep/'state.dcs').read_bytes()==expected,'deterministic-replay',tag)
            replay(contract,state,wire,nextdir,reject=True);check(nextstate.read_bytes()==expected,'no-clobber',tag)
            details[tag]={'value':val,'sequence':nextseq,'static_gas':static,'gas_used':gas,'state_sha256':sha(expected),'batch_sha256':sha(raw)}
            return nextstate,wire,val,nextseq
        path,ident=contract('branch','if(operand==0){return current;}else{return current+operand;}')
        idir=mkdir('initial')
        if reference_supports_chain:
            prior=mkdir('prior-initial');init(path,ident.hex(),20,prior,exe=reference)
            check((prior/'state.dcs').read_bytes()==state0(ident,20),'prior-state-bytes','exact previous initial state')
        else:init(path,ident.hex(),20,idir,reject=True,exe=reference)
        init(path,'0'*64,20,idir,reject=True)
        r=init(path,ident.hex(),20,idir);s=idir/'state.dcs';raw=state0(ident,20)
        check(s.read_bytes()==raw and r['state_sha256']==sha(raw) and r['head_sha256']==raw[-32:].hex() and r['sequence']=='0','canonical-initial','branch')
        init(path,ident.hex(),21,idir,reject=True)
        nextstate,b1,value,seq=success(path,ident,s,[0,2,0],30,0,20,'branch','round1')
        third,b2,value,seq=success(path,ident,nextstate,[-2]+[0]*62+[22],640,seq,value,'branch','round2-64')
        check(value==42 and seq==67,'multi-batch','64 input maximum')
        empty=mkdir('reject');replay(path,nextstate,b1,empty,reject=True);check(not list(empty.iterdir()),'stale-predecessor','old pinned batch cannot replay against new state')
        low=mkdir('low');mkbatch(s,29,[0,0,0],low);replay(path,s,low/'batch.dct',empty,reject=True);check(not list(empty.iterdir()),'static-gas-refusal','budget below 30 conservative')
        for gas,inputs in [(0,[1]),(65537,[1]),(100,[]),(100,[1]*65)]:
            p=mkdir('bad-batch-'+str(len(list(root.iterdir()))));mkbatch(s,gas,inputs,p,reject=True);check(not list(p.iterdir()),'batch-bound-refusal',(gas,len(inputs)))
        goodpins=pins(path,s,b1)
        for k in range(3):
            wrong=goodpins.copy();wrong[k]='0'*64;replay(path,s,b1,empty,wrong,reject=True);verify(path,s,b1,nextstate,wrong,reject=True);check(not list(empty.iterdir()),'pin-refusal',k)
        badstate=root/'bad.dcs';badbatch=root/'bad.dct'
        for data in (raw[:83],raw+b'\0',b'X'+raw[1:],raw[:-1]+bytes([raw[-1]^1])):
            badstate.write_bytes(data);replay(path,badstate,b1,empty,reject=True);check(not list(empty.iterdir()),'state-framing-refusal',len(data))
        orig=b1.read_bytes()
        for data in (orig[:47],orig[:-1],orig+b'\0',b'X'+orig[1:],orig[:44]+(2**32-1).to_bytes(4,'little')+orig[48:],orig[:4]+b'\0'*32+orig[36:]):
            badbatch.write_bytes(data);replay(path,s,badbatch,empty,reject=True);check(not list(empty.iterdir()),'batch-framing-refusal',len(data))
        badstate.write_bytes(nextstate.read_bytes()[:-1]+bytes([nextstate.read_bytes()[-1]^1]));verify(path,s,b1,badstate,reject=True);check(True,'next-state-refusal','tampered head')
        overflow=nextstate.read_bytes()[:36]+struct.pack('<Q',2**64-1)+nextstate.read_bytes()[44:]
        badstate.write_bytes(overflow);badbatch.write_bytes(batch(overflow,100,[0]));replay(path,badstate,badbatch,empty,reject=True);check(not list(empty.iterdir()),'sequence-overflow','no wrap')
        for mode,expr,start,inputs in [('divide','return current/operand;',100,[2,0]),('add','return current+operand;',a.MAX-1,[1,1]),('branch','if(operand==0){return current;}else{return current+operand;}',a.MAX-1,[1,0,1])]:
            c,h=contract('fault-'+mode,expr);d=mkdir('fault-'+mode+'-initial');init(c,h.hex(),start,d);st=d/'state.dcs';w=mkdir('fault-'+mode+'-batch');mkbatch(st,100,inputs,w);bt=w/'batch.dct'
            before=st.read_bytes();replay(c,st,bt,empty,reject=True);check(st.read_bytes()==before==state0(h,start) and not list(empty.iterdir()),'rollback-after-prior-success',mode)
        other,h=contract('other','return current-operand;');replay(other,s,b1,empty,reject=True);check(not list(empty.iterdir()),'contract-mismatch','different valid contract')
        alias=root/'alias';alias.symlink_to(s)
        run('batch',alias,'--state-sha256',sha(s.read_bytes()),'--gas','100','--input','1','--into',empty,reject=True);check(not list(empty.iterdir()),'symlink-input-refusal','state')
        destalias=root/'output-alias';destalias.symlink_to(empty,target_is_directory=True)
        run('replay',path,s,b1,*flags(goodpins),'--into',destalias,reject=True);check(not list(empty.iterdir()),'symlink-output-refusal','directory')
    return {'binary_sha256':sha(binary.read_bytes()),'reference_sha256':sha(reference.read_bytes()),'counts':dict(counts),'batches':details,'proof':False}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);p.add_argument('--reference-supports-chain',action='store_true');p.add_argument('--report',type=Path)
    args=p.parse_args();result=qualify(args.dur,args.reference,args.reference_supports_chain);text=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.report:
        with args.report.open('x') as file:file.write(text)
    print(text,end='')
