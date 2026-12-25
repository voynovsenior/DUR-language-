#!/usr/bin/env python3
"""Finite, pinned DUR IR8 -> JavaScript differential execution. POSIX host only."""
import argparse, hashlib, json, os, re, selectors, signal, stat, subprocess, tempfile, time
from pathlib import Path

PROFILE="genesis-trinity-vectors-js-v1"
TRAPS={"overflow","division_by_zero","invalid_shift"}
MAX_COUNT=64; MAX_TOOL=160*1024*1024; MAX_SOURCE=262144; MAX_VECTORS=65536
MAX_WIRE=262144; MAX_JS=2*1024*1024; MAX_REPORT=128*1024
MIN=-(1<<63);MAX=(1<<63)-1
PIN=re.compile(r"[0-9a-f]{64}\Z")
NAME=re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}\Z")
DEC=re.compile(r"(0|-?[1-9][0-9]{0,18})\Z")
class Refusal(Exception):pass

def sha(data):return hashlib.sha256(data).hexdigest()
def fail(message):raise Refusal(message)
def read_regular(path,limit):
    # Reject symlinks for user data; tool paths are resolved by the caller.
    flags=os.O_RDONLY|os.O_NONBLOCK|os.O_NOFOLLOW
    fd=os.open(path,flags)
    with os.fdopen(fd,"rb") as f:
        meta=os.fstat(f.fileno())
        if not stat.S_ISREG(meta.st_mode) or not 0<meta.st_size<=limit:fail("nonregular or oversized input")
        data=f.read(limit+1)
        if len(data)!=meta.st_size or len(data)>limit:fail("input changed or exceeds bound")
        return data

def tool_copy(path,pin,dest):
    if not PIN.fullmatch(pin):fail("invalid SHA-256 pin")
    if not path.is_absolute():fail("trusted tool path must be absolute")
    data=read_regular(path.resolve(strict=True),MAX_TOOL)
    if sha(data)!=pin:fail("trusted tool SHA-256 mismatch")
    with dest.open("xb") as f:f.write(data)
    dest.chmod(0o500)

def unique_object(items):
    obj={}
    for k,v in items:
        if k in obj:fail("duplicate JSON key")
        obj[k]=v
    return obj

def load_json(data):
    return json.loads(data.decode("utf8"),object_pairs_hook=unique_object,
        parse_constant=lambda _:fail("nonfinite JSON value"))

def is_i64(x):return type(x) is str and DEC.fullmatch(x) is not None and MIN<=int(x)<=MAX
def validate_rows(data):
    obj=load_json(data)
    if not isinstance(obj,dict) or set(obj)!={"format","vectors"} or obj["format"]!="dur-trinity-vectors-v1":fail("invalid vectors schema")
    rows=obj["vectors"]
    if not isinstance(rows,list) or not 1<=len(rows)<=MAX_COUNT:fail("vector count outside 1..64")
    for row in rows:
        if not isinstance(row,dict) or set(row)!={"function","args"}:fail("invalid vector row")
        name,values=row["function"],row["args"]
        if type(name) is not str or not NAME.fullmatch(name):fail("unsupported function identifier")
        if not isinstance(values,list) or len(values)>16 or any(type(v) is not bool and not is_i64(v) for v in values):fail("arguments require primitive bool or canonical signed i64 string, maximum 16")
    return rows

def run_bounded(argv,root,deadline,limit):
    # Trust applies only to explicitly pinned tools; this is not sandboxing.
    # POSIX new session gives a best-effort process-group kill on expiry.
    left=deadline-time.monotonic()
    if left<=0:fail("overall deadline")
    end=time.monotonic()+min(left,10)
    p=subprocess.Popen([str(x) for x in argv],cwd=root,stdin=subprocess.DEVNULL,
      stdout=subprocess.PIPE,stderr=subprocess.PIPE,env={"LANG":"C","LC_ALL":"C","HOME":str(root)},start_new_session=True)
    bufs={p.stdout:bytearray(),p.stderr:bytearray()}
    sel=selectors.DefaultSelector()
    try:
        for pipe in bufs:
            os.set_blocking(pipe.fileno(),False);sel.register(pipe,selectors.EVENT_READ)
        while sel.get_map():
            remain=end-time.monotonic()
            if remain<=0:fail("tool deadline exceeded")
            for key,_ in sel.select(remain):
                stream=key.fileobj
                try:data=os.read(stream.fileno(),65536)
                except BlockingIOError:continue
                if not data:sel.unregister(stream);continue
                bufs[stream].extend(data)
                if len(bufs[p.stdout])+len(bufs[p.stderr])>limit:fail("tool output limit exceeded")
        remain=end-time.monotonic()
        if remain<=0:fail("tool deadline exceeded")
        try:rc=p.wait(timeout=remain)
        except subprocess.TimeoutExpired:fail("tool deadline exceeded")
        if rc!=0 or bufs[p.stderr]:fail("tool failure; no comparison available")
        return bytes(bufs[p.stdout])
    finally:
        if p.poll() is None or sel.get_map():
            try:os.killpg(p.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            try:p.wait(timeout=1)
            except subprocess.TimeoutExpired:pass
        sel.close()
        p.stdout.close();p.stderr.close()

def vm_value(raw):
    obj=load_json(raw)
    if not isinstance(obj,dict) or obj.get("profile")!="genesis-typed-vm-v1":fail("invalid VM report")
    if obj.get("outcome")=="returned":
        v=obj.get("value")
        if isinstance(v,dict) and set(v)=={"int"} and is_i64(v["int"]):return ["i64",v["int"]]
        if isinstance(v,dict) and set(v)=={"bool"} and type(v["bool"]) is bool:return ["bool",v["bool"]]
    if obj.get("outcome")=="trapped":
        t=obj.get("trap");k=t.get("kind") if isinstance(t,dict) else None
        if k in TRAPS:return ["trap",k]
    fail("unsupported VM outcome (budget, profile or invalid vector)")

DRIVER="""import * as d from './module.mjs';
import fs from 'node:fs';
const rows=JSON.parse(fs.readFileSync('./vectors.json','utf8'));
for(const row of rows){
  const symbol='dur_fn_'+row.function.replace(/_/g,'_5f');
  try {
    const fn=d[symbol];if(typeof fn!=='function') throw Error('missing export');
    const args=row.args.map(v=>typeof v==='string'?BigInt(v):v);
    const v=fn(...args);
    if(typeof v==='bigint') console.log(JSON.stringify(['i64',v.toString()]));
    else if(typeof v==='boolean') console.log(JSON.stringify(['bool',v]));
    else console.log(JSON.stringify(['error','unexpected_return_type']));
  } catch(e) {
    if(e instanceof d.DurTrap) console.log(JSON.stringify(['trap',e.kind]));
    else console.log(JSON.stringify(['error',e?.name==='TypeError'?'TypeError':e?.name==='RangeError'?'RangeError':'unexpected_exception']));
  }
}
"""
def js_values(raw,n):
    lines=raw.splitlines()
    if len(lines)!=n:fail("unexpected Node report row count")
    values=[]
    for line in lines:
        v=load_json(line)
        if not isinstance(v,list) or len(v)!=2:fail("invalid Node row")
        tag,x=v
        # Invalid generated output is a concrete divergence, not a match.
        if tag=="i64" and is_i64(x) or tag=="bool" and type(x) is bool or tag=="trap" and type(x) is str and x in TRAPS:
            values.append(v)
        elif tag=="error" and x in ("TypeError","RangeError","unexpected_return_type","unexpected_exception"):
            values.append(v)
        else:values.append(["error","invalid_result_schema"])
    return values

def qualify(input_file,vector_file,compiler,compiler_pin,node,node_pin,*,_test_transform=None):
    report={"profile":PROFILE,"scope":"finite selected tests only; not mathematical equivalence or OS isolation","proof":False,"status":"UNSUPPORTED","compiler_sha256":compiler_pin,"node_sha256":node_pin,"vector_count":0,"matched":0,"mismatches":[],"observations":[]}
    try:
        if os.name!="posix":fail("POSIX process-group host required")
        data=read_regular(input_file,MAX_SOURCE);vectors=read_regular(vector_file,MAX_VECTORS)
        rows=validate_rows(vectors);report.update(source_sha256=sha(data),vectors_sha256=sha(vectors),vector_count=len(rows))
        if input_file.suffix not in (".dur",".durir"):fail("input extension must be .dur or .durir")
        deadline=time.monotonic()+90
        with tempfile.TemporaryDirectory(prefix="dur-trinity-") as work:
            root=Path(work);c=root/"compiler";n=root/"node"
            tool_copy(compiler,compiler_pin,c);tool_copy(node,node_pin,n)
            source=root/("input"+input_file.suffix);source.write_bytes(data)
            ir=run_bounded([c,"typed","ir",source],root,deadline,MAX_WIRE)
            if not ir.startswith(b"DURIR 8 i64-bool-checked\n"):fail("unsupported typed IR profile")
            if input_file.suffix==".durir" and data!=ir:fail("noncanonical typed IR input")
            wire=root/"canonical.durir";wire.write_bytes(ir);report["ir_sha256"]=sha(ir)
            output=run_bounded([c,"typed","convert",wire,"--to","javascript"],root,deadline,MAX_JS)
            # Test-only mutation seam: never exposed via CLI or user files.
            if _test_transform is not None:output=_test_transform(output)
            report["javascript_sha256"]=sha(output);(root/"module.mjs").write_bytes(output)
            expected=[]
            for row in rows:
                args=[c,"typed","run",wire,"--function",row["function"],"--fuel","65536"]
                for value in row["args"]:args.extend(["--arg",str(value).lower()])
                expected.append(vm_value(run_bounded(args,root,deadline,MAX_REPORT)))
            (root/"driver.mjs").write_text(DRIVER,encoding="utf8")
            (root/"vectors.json").write_text(json.dumps(rows,ensure_ascii=True,separators=(",",":")),encoding="ascii")
            actual=js_values(run_bounded([n,root/"driver.mjs"],root,deadline,MAX_REPORT),len(rows))
            for idx,(left,right) in enumerate(zip(expected,actual)):
                observation={"index":idx,"function":rows[idx]["function"],"vm":left,"node":right}
                report["observations"].append(observation)
                if left==right:report["matched"]+=1
                else:report["mismatches"].append(observation)
            report["status"]="FAILED" if report["mismatches"] else "MATCHED_TESTS"
    except (Refusal,OSError,ValueError,TypeError,KeyError,RecursionError) as e:
        report["reason"]=str(e)[:240]
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("input","vectors","compiler","node"):p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--compiler-sha256",required=True);p.add_argument("--node-sha256",required=True)
    a=p.parse_args()
    report=qualify(a.input,a.vectors,a.compiler,a.compiler_sha256,a.node,a.node_sha256)
    print(json.dumps(report,ensure_ascii=True,separators=(",",":")))
    return {"MATCHED_TESTS":0,"FAILED":1,"UNSUPPORTED":2}[report["status"]]
if __name__=="__main__":raise SystemExit(main())
