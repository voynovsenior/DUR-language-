#!/usr/bin/env python3
"""Independent wire/hash oracle + native C witness for controlled local fixture."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile

def sha(b):
    return hashlib.sha256(b).digest()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("compiler", type=Path)
    ap.add_argument("--cc", default="cc")
    args = ap.parse_args()
    compiler = args.compiler.resolve()
    with tempfile.TemporaryDirectory(prefix="genesis-chain-oracle-") as tmp:
        root = Path(tmp)
        for directory in ["initial", "next", "repeat"]:
            (root / directory).mkdir()
        source = root / "contract.dur"
        source.write_text("int transition(int current,int operand){return current+operand;}\n"
                          "int main(){return transition(transition(transition(10,2),-5),35);}\n",encoding="ascii")
        ir = root / "contract.durir"
        def cli(*arg):
            return subprocess.check_output([str(compiler), *map(str,arg)],timeout=15)
        cli("typed","ir",source,"--out",ir)
        contract_hash = sha(ir.read_bytes())
        c = contract_hash.hex()
        initial = root / "initial/state.dcs"
        batch = root / "initial/batch.dct"
        cli("chain","init",ir,"--contract-sha256",c,"--value",10,"--into",initial.parent)
        value0 = struct.pack("<q",10)
        head0 = sha(b"DURCHAIN-GENESIS-STATE-v1\0" + contract_hash + value0)
        state0 = b"DCS1" + contract_hash + struct.pack("<Q",0) + value0 + head0
        assert initial.read_bytes() == state0
        state_hash = sha(state0)
        cli("chain","batch",initial,"--state-sha256",state_hash.hex(),"--gas",100,
            "--input",2,"--input",-5,"--input",35,"--into",batch.parent)
        wire_batch = b"DCT1" + state_hash + struct.pack("<QIqqq",100,3,2,-5,35)
        assert batch.read_bytes() == wire_batch
        batch_hash = sha(wire_batch)
        flags = ["--contract-sha256",c,"--state-sha256",state_hash.hex(),"--batch-sha256",batch_hash.hex()]
        result = json.loads(cli("chain","replay",ir,initial,batch,*flags,"--into",root/"next"))
        assert result["value"]=="42" and result["sequence"]=="3"
        assert result["static_gas"]==result["gas_used"]==12
        head1 = sha(b"DURCHAIN-TRANSITION-HEAD-v1\0" + state_hash + batch_hash +
                    struct.pack("<QqQ",3,42,12))
        state1 = b"DCS1" + contract_hash + struct.pack("<Qq",3,42) + head1
        assert (root/"next/state.dcs").read_bytes()==state1
        assert result["head_sha256"]==head1.hex() and result["state_sha256"]==sha(state1).hex()
        again = json.loads(cli("chain","replay",ir,initial,batch,*flags,"--into",root/"repeat"))
        assert again==result and (root/"repeat/state.dcs").read_bytes()==state1
        verified=json.loads(cli("chain","verify",ir,initial,batch,root/"next/state.dcs",*flags))
        assert verified["action"]=="verified" and verified["state_sha256"]==sha(state1).hex()
        c_file=root/"contract.c";native=root/"native"
        cli("typed","convert",ir,"--to","c","--out",c_file)
        subprocess.run([args.cc,"-std=c11","-O2",str(c_file),"-o",str(native)],check=True,timeout=30)
        native_value=subprocess.check_output([str(native)],timeout=10).decode().strip()
        assert native_value==result["value"]
        print(json.dumps({"profile":"genesis-local-chain-independent-oracle-v1","native_value":native_value,
                          "contract_sha256":c,"initial_sha256":state_hash.hex(),"batch_sha256":batch_hash.hex(),
                          "next_sha256":sha(state1).hex(),"head_sha256":head1.hex(),"gas_used":12,
                          "deterministic_replay":True,"verify":True,
                          "scope":"single fixture native C main witness; not consensus"},sort_keys=True))
if __name__=="__main__":
    main()
