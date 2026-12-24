#!/usr/bin/env python3
"""Bind specific source and compiler bytes to the canonical IR before Sentinel."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import selectors
import signal
import subprocess
import sys
import tempfile
import time

import sentinel

COMPILER_LIMIT=128*1024*1024
TIMEOUT=10.0
PROVENANCE_PROFILE="dur3-source-replay-v1"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def lower_snapshot(binary, source, *, typed=False):
    """Run an explicitly trusted compiler snapshot, not an arbitrary untrusted binary."""
    with tempfile.TemporaryDirectory(prefix="dur-source-replay-") as directory:
        root=Path(directory)
        tool=root/"dur-genesis"
        tool.write_bytes(binary)
        tool.chmod(0o500)
        input_path=root/"input.dur"
        input_path.write_bytes(source)
        input_path.chmod(0o400)
        # No shell, no inherited environment or stdin. Read stdout under
        # a deadline with a hard memory cap; diagnostics are not replayed.
        env={"LANG":"C","LC_ALL":"C","TZ":"UTC","PATH":os.defpath,
             "HOME":directory,"TMPDIR":directory}
        args=[str(tool)] + (["typed", "ir"] if typed else ["ir"]) + [str(input_path)]
        with subprocess.Popen(args,cwd=directory,env=env,
                              stdin=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                              stdout=subprocess.PIPE,start_new_session=True) as proc:
            completed=False
            try:
                deadline=time.monotonic()+TIMEOUT
                result=bytearray()
                with selectors.DefaultSelector() as selector:
                    selector.register(proc.stdout,selectors.EVENT_READ)
                    while True:
                        time_left=deadline-time.monotonic()
                        sentinel.require(time_left>0,"compiler timed out")
                        sentinel.require(selector.select(time_left),"compiler timed out")
                        chunk=os.read(proc.stdout.fileno(),min(65536,sentinel.MAX_IR+1-len(result)))
                        if not chunk:
                            break
                        result.extend(chunk)
                        sentinel.require(len(result)<=sentinel.MAX_IR,"compiler stdout exceeds IR limit")
                code=proc.wait(timeout=max(0,deadline-time.monotonic()))
                sentinel.require(code==0,"compiler rejected source or failed (exit %d)"%code)
                completed=True
                return bytes(result)
            except subprocess.TimeoutExpired as e:
                raise sentinel.Unknown("compiler timed out") from e
            finally:
                # The tool must be trusted; process-group cleanup is for
                # deadline/size failures, not an isolation barrier.
                if not completed:
                    try:
                        os.killpg(proc.pid,signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    proc.wait()


def replay_inputs(dur,source_path,ir_path,object_path,report):
    """Populate provenance once; return immutable snapshots on exact match."""
    report.update(provenance_profile=PROVENANCE_PROFILE,source_ir_match=False,
                  provenance_scope="canonical lowering replay by supplied compiler snapshot; not independent frontend or linked-code proof")
    try:
        # Keep independent in-memory snapshots of all user input before
        # invocation; compiler gets only the copied source and never writes
        # to any supplied input path.
        source=sentinel.read_bounded(source_path,sentinel.MAX_SOURCE,"source")
        report["source_sha256"]=digest(source)
        ir=sentinel.read_bounded(ir_path,sentinel.MAX_IR,"IR")
        report["ir_sha256"]=digest(ir)
        obj=sentinel.read_bounded(object_path,sentinel.MAX_OBJECT,"object")
        report["object_sha256"]=digest(obj)
        path=Path(dur).absolute()
        sentinel.require(os.access(path,os.X_OK),"compiler path is not executable")
        binary=sentinel.read_bounded(path,COMPILER_LIMIT,"compiler")
        report["compiler_sha256"]=digest(binary)
        reproduced=lower_snapshot(binary,source)
        report["reproduced_ir_sha256"]=digest(reproduced)
        if reproduced!=ir:
            report.update(status="SOURCE_IR_MISMATCH",reason="compiler-emitted canonical IR differs from supplied IR")
            return None
        report["source_ir_match"]=True
        return source,ir,obj
    except (OSError,ValueError,subprocess.SubprocessError) as e:
        report["reason"]=str(e)
        return None


def replay(dur,source_path,ir_path,object_path,name):
    report=sentinel.result_base(name)
    snapshots=replay_inputs(dur,source_path,ir_path,object_path,report)
    if snapshots is not None:
        source,ir,obj=snapshots
        report.update(sentinel.check(ir,obj,name,source))
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dur",required=True,type=Path,help="trusted local dur-genesis executable path")
    p.add_argument("source",type=Path);p.add_argument("ir",type=Path);p.add_argument("object",type=Path)
    p.add_argument("function")
    a=p.parse_args()
    result=replay(a.dur,a.source,a.ir,a.object,a.function)
    print(json.dumps(result,sort_keys=True))
    sys.exit(0 if result["status"]=="VERIFIED_LEAF" else 3 if result["status"]=="SOURCE_IR_MISMATCH" else 2)
