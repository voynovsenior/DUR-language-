#!/usr/bin/env python3
"""Independent Ed25519/hashlib reference for local signed update transitions."""
import argparse, hashlib, json, os, random, struct, subprocess, tempfile
from pathlib import Path
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
M=b'DUR-SIGNED-MANIFEST-V1';T=b'DUR-SIGNED-TRANSITION-V1';MAX=2**63-1

def H(b):return hashlib.sha256(b).digest()
def manifest(target,rev,artifact):return b'DSM1'+target+struct.pack('<qq',rev,len(artifact))+H(artifact)
def frame(pk,target,pin,prev,next,sig,link,artifact):return b'DST1'+pk+target+pin+prev+next+sig+link+artifact
def err(n):return f'ERR {n}\n0\n'.encode()
def verify(pk,msg,sig):
    try:Ed25519PublicKey.from_public_bytes(pk).verify(sig,msg);return True
    except (InvalidSignature,ValueError):return False
def oracle(b):
    if not 396<=len(b)<=4493 or b[:4]!=b'DST1':return err(94)
    pk,target,pin,old,new,sig,link,artifact=b[4:36],b[36:68],b[68:100],b[100:184],b[184:268],b[268:332],b[332:396],b[396:]
    if old[:4]!=b'DSM1' or new[:4]!=b'DSM1':return err(91)
    previous,old_size=struct.unpack_from('<qq',old,36);revision,size=struct.unpack_from('<qq',new,36)
    if previous<0 or revision<0:return err(92)
    if not 0<=old_size<=4096:return err(93)
    if old[4:36]!=target or H(old)!=pin:return err(95)
    if revision<=previous:return err(96)
    if not 0<=size<=4096 or len(artifact)>4096:return err(93)
    if new[4:36]!=target or size!=len(artifact) or H(artifact)!=new[52:84] or not verify(pk,M+new,sig):return err(97)
    if not verify(pk,T+pin+new,link):return err(98)
    return b'NEXT '+H(new).hex().encode()+b'\n0\n'
def flip(x,i):return x[:i]+bytes([x[i]^1])+x[i+1:]
def main():
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/signed_manifest');args=p.parse_args();compiler=args.compiler.resolve(strict=True);src=args.source_dir.resolve(strict=True)
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None);env.pop('DUR_NET_ADDR',None)
    # Deliberately public RFC 8032 seed. No secret production signing material.
    signer=Ed25519PrivateKey.from_private_bytes(bytes.fromhex('9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60'));pk=signer.public_key().public_bytes_raw()
    assert pk.hex()=='d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a'
    with tempfile.TemporaryDirectory(prefix='dur-dst1-') as td:
        root=Path(td);store=root/'store';store.mkdir();case=store/'transition.dst';binary=root/('transition.exe' if os.name=='nt' else 'transition')
        subprocess.run([compiler,'check',src/'transition_demo.dur'],check=True,env=env,timeout=60)
        subprocess.run([compiler,'build',src/'transition_demo.dur',binary],check=True,env=env,timeout=240)
        def run(e):
            c=subprocess.run([binary],check=True,capture_output=True,env=e,timeout=10);assert not c.stderr,c;return c.stdout
        assert run(env)==b'-1\n';tenv=dict(env,DUR_STORAGE_ROOT=str(store));assert run(tenv)==b'-2\n';counts={}
        def test(data):
            case.write_bytes(data);expected=oracle(data);actual=run(tenv);assert actual==expected,(data.hex(),expected,actual);assert case.read_bytes()==data;k='accepted' if actual.startswith(b'NEXT') else actual.splitlines()[0].decode();counts[k]=counts.get(k,0)+1;return actual
        def signed(old,new,artifact,target,pin=None):
            if pin is None:pin=H(old)
            return frame(pk,target,pin,old,new,signer.sign(M+new),signer.sign(T+pin+new),artifact)
        rng=random.Random(51)
        for k,n in enumerate([0,1,2,31,32,63,64,127,128,255,256,1024,2048,4095,4096]+[rng.randrange(4097) for _ in range(50)]):
            target=rng.randbytes(32);data=rng.randbytes(n);old_rev=[0,1,42,MAX-1][k%4];new_rev=old_rev+1
            old=manifest(target,old_rev,b'old');new=manifest(target,new_rev,data);good=signed(old,new,data,target);assert test(good).startswith(b'NEXT')
            for i in [4,36,68,100,104,144,184,188,216,236,268,332]:test(flip(good,i))
            if n:test(flip(good,len(good)-1))
            test(good+b'\0');test(good[:-1]);test(signed(new,new,data,target));test(signed(old,manifest(target,old_rev,data),data,target))
            if old_rev>0:test(signed(old,manifest(target,old_rev-1,data),data,target))
            # Wrong pre-existing pin/target is a caller state mismatch, not accepted.
            test(signed(old,new,data,target,pin=bytes(32)))
        for b in [b'',b'DST1',bytes(4494)]:test(b)
        target=rng.randbytes(32);data=b'edge';old=manifest(target,1,b'old');new=manifest(target,2,data);pin=H(old)
        other=Ed25519PrivateKey.from_private_bytes(bytes(range(32)))  # public test seed
        test(frame(pk,target,pin,old,new,other.sign(M+new),signer.sign(T+pin+new),data))
        test(frame(pk,target,pin,old,new,signer.sign(M+new),other.sign(T+pin+new),data))
        test(signed(manifest(target,-1,b'old'),new,data,target))
        test(signed(old,manifest(target,-1,data),data,target))
        test(signed(old[:44]+struct.pack('<q',4097)+old[52:],new,data,target))
        test(signed(old,manifest(bytes(32),2,data),data,target))
        alternate=manifest(target,1,b'another valid predecessor');alternate_pin=H(alternate)
        test(frame(pk,target,alternate_pin,alternate,new,signer.sign(M+new),signer.sign(T+pin+new),data))
        target=rng.randbytes(32);previous=manifest(target,0,b'initial');pin=H(previous);replays=0
        for revision in range(1,17):
            artifact=rng.randbytes(revision);next=manifest(target,revision,artifact)
            data=signed(previous,next,artifact,target,pin);out=test(data);assert out.startswith(b'NEXT');next_pin=bytes.fromhex(out.splitlines()[0][5:].decode());assert next_pin==H(next)
            # Advance simulated caller state, then test the preceding signed envelope again.
            assert test(frame(pk,target,next_pin,next,next,data[268:332],data[332:396],artifact))==err(96);replays+=1
            assert test(frame(pk,target,next_pin,previous,next,data[268:332],data[332:396],artifact))==err(95);replays+=1
            previous=next;pin=next_pin
        print(json.dumps({'profile':'native-dur-next-signed-transition','compiler_sha256':H(compiler.read_bytes()).hex(),'native_sha256':H(binary.read_bytes()).hex(),'source_sha256':{n:H((src/n).read_bytes()).hex() for n in ('signed_manifest.dur','signed_transition.dur','transition_demo.dur')},'cases':sum(counts.values()),'counts':counts,'simulated_state_transitions':16,'replay_refusals':replays,'authority_checks':2,'passed':True},indent=2,sort_keys=True))
if __name__=='__main__':main()
